"""Version-independent planning, execution admission and shared attempt limits."""

import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
import yaml

import alphadiana as ad
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.workflows.campaign import CampaignPlan, plan_campaign
from alphadiana.workflows.task_dispatcher import TaskDispatcher


def manifest(tmp_path, *, tasks=2, samples=1):
    return {
        "schema_version": 1,
        "campaign_id": "version-comparison",
        "max_concurrent_attempts": 2,
        "defaults": {
            "data": {
                "name": "custom",
                "config": {
                    "problems": [
                        {"id": f"t{i}", "problem": "1+1?", "answer": "2"}
                        for i in range(tasks)
                    ]
                },
            },
            "scorer": {"name": "numeric"},
            "output_dir": str(tmp_path / "results"),
            "num_samples": samples,
            "max_concurrent": 4,
            "strict_report": True,
        },
        "variants": [
            {
                "agent": {
                    "name": harness,
                    "version": version,
                    "config": {"software_version": version},
                }
            }
            for harness in ("campaign_fixture_a", "campaign_fixture_b")
            for version in ("v1", "v2")
        ],
    }


def test_matrix_planning_counts_samples_without_allocating(tmp_path):
    raw = manifest(tmp_path, tasks=100, samples=3)
    original = copy.deepcopy(raw)
    plan = plan_campaign(raw)
    assert plan.summary()["expected_samples"] == 1200
    assert len({run.run_id for run in plan.runs}) == 4
    assert len({run.variant_id for run in plan.runs}) == 4
    assert raw == original
    assert not (tmp_path / "results").exists()
    raw["variants"][0]["agent"]["config"]["software_version"] = "changed"
    assert plan.runs[0].configuration().agent_config["software_version"] == "v1"


def test_python_yaml_and_frozen_plan_share_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXTURE_KEY", "private-one")
    raw = manifest(tmp_path)
    for variant in raw["variants"]:
        variant["agent"]["config"]["api_key"] = "${FIXTURE_KEY}"
    path = tmp_path / "campaign.yaml"
    path.write_text(yaml.safe_dump(raw))
    yaml_plan = plan_campaign(path)
    python_plan = ad.campaign(
        [
            ad.agent(
                item["agent"]["name"],
                version=item["agent"]["version"],
                **item["agent"]["config"],
            )
            for item in raw["variants"]
        ],
        data=ad.dataset("custom", **raw["defaults"]["data"]["config"]),
        scorer=ad.scorer.create("numeric"),
        campaign_id=raw["campaign_id"],
        max_concurrent_attempts=2,
        **{
            key: value
            for key, value in raw["defaults"].items()
            if key not in {"data", "scorer"}
        },
    )
    assert yaml_plan.summary() == python_plan.summary()
    frozen = tmp_path / "frozen.json"
    yaml_plan.save(frozen)
    assert frozen.stat().st_mode & 0o777 == 0o600
    assert "private-one" not in frozen.read_text()
    assert "${FIXTURE_KEY}" in frozen.read_text()
    monkeypatch.setenv("FIXTURE_KEY", "private-two")
    loaded = CampaignPlan.load(frozen)
    assert loaded.summary() == yaml_plan.summary()
    assert loaded.runs[0].configuration().agent_config["api_key"] == "private-two"
    assert "private-two" not in json.dumps(loaded.summary())
    assert (
        loaded.runs[0].configuration_digest
        == plan_campaign(raw).runs[0].configuration_digest
    )
    raw["variants"][0]["agent"]["config"]["max_tokens"] = 30
    assert (
        plan_campaign(raw).runs[0].configuration_digest
        != loaded.runs[0].configuration_digest
    )


@pytest.mark.parametrize(
    "change",
    ["duplicate", "explicit-id", "run-id", "unknown", "secret", "cap", "samples"],
)
def test_bad_plans_refuse_before_creating_output(tmp_path, change):
    raw = manifest(tmp_path)
    if change == "duplicate":
        raw["variants"].append(copy.deepcopy(raw["variants"][0]))
    elif change == "explicit-id":
        for variant in raw["variants"]:
            variant["id"] = "same"
    elif change == "run-id":
        raw["defaults"]["run_id"] = "overwrite"
    elif change == "unknown":
        raw["defaults"]["num_sample"] = 3
    elif change == "secret":
        raw["variants"][0]["agent"]["config"]["api_key"] = "do-not-save"
    elif change == "cap":
        raw["max_concurrent_attempts"] = True
    else:
        raw["defaults"]["num_samples"] = 0
    with pytest.raises(ValueError):
        plan_campaign(raw)
    assert not (tmp_path / "results").exists()


@pytest.fixture
def harnesses(monkeypatch):
    from alphadiana.workflows.setup.components import (
        AgentRegistry,
        register_builtin_components,
    )

    register_builtin_components()
    lock = threading.Lock()
    state = {"active": 0, "peak": 0, "calls": 0, "identity": "image-1", "closed": 0}

    class Subject(Agent):
        def setup(self, config):
            self.software = config["software_version"]

        def execution_identity(self):
            return {"image": state["identity"], "version": self.software}

        def solve(self, task, sandbox=None):
            with lock:
                state["active"] += 1
                state["calls"] += 1
                state["peak"] = max(state["peak"], state["active"])
            try:
                threading.Event().wait(0.02)
                return AgentResponse(answer="2")
            finally:
                with lock:
                    state["active"] -= 1

        def teardown(self):
            with lock:
                state["closed"] += 1

    for name in ("campaign_fixture_a", "campaign_fixture_b"):
        monkeypatch.setitem(AgentRegistry._registry, name, Subject)
    return state


def test_campaign_executes_all_variants_under_one_attempt_limit_and_resumes(
    tmp_path, harnesses
):
    plan = plan_campaign(manifest(tmp_path, tasks=4, samples=2))
    summaries = plan.run()
    assert len(summaries) == 4
    assert all(summary.valid_scored == 8 for summary in summaries)
    assert harnesses["peak"] == 2
    assert harnesses["active"] == 0 and harnesses["calls"] == 32
    before = [artifact.path.read_bytes() for artifact in plan.artifacts()]
    assert all(summary.valid_scored == 8 for summary in plan.run())
    assert harnesses["calls"] == 32
    assert [artifact.path.read_bytes() for artifact in plan.artifacts()] == before
    analysis = ad.analyzer(plan.artifacts()).compute()
    assert len(analysis["sources"]) == 4
    harnesses["identity"] = "image-2"
    assert plan.run() == [None] * 4
    assert harnesses["calls"] == 32
    assert [artifact.path.read_bytes() for artifact in plan.artifacts()] == before


def test_actual_task_content_drift_refuses_resume(tmp_path, harnesses, monkeypatch):
    from alphadiana.benchmarks.custom.benchmark import CustomBenchmark

    plan = plan_campaign(manifest(tmp_path))
    assert all(summary.valid_scored == 2 for summary in plan.run())
    before = harnesses["calls"]
    original = CustomBenchmark.load_tasks

    def changed(self, config):
        return [replace(task, ground_truth="3") for task in original(self, config)]

    monkeypatch.setattr(CustomBenchmark, "load_tasks", changed)
    assert plan.run() == [None] * 4
    assert harnesses["calls"] == before


def test_invalid_variant_prevents_starting_other_variants(tmp_path, harnesses):
    raw = manifest(tmp_path)
    raw["variants"][-1]["agent"]["name"] = "not_registered"
    with pytest.raises(KeyError):
        plan_campaign(raw).run()
    assert harnesses["calls"] == 0
    assert not (tmp_path / "results").exists()


def test_retry_releases_campaign_slot_during_backoff(monkeypatch):
    import alphadiana.workflows.task_dispatcher as module

    limiter = threading.BoundedSemaphore(1)
    calls = []
    retry = TaskDispatcher(task_retries=1, attempt_limiter=limiter)
    task = BenchmarkTask("one", "question", "2")

    def solve(item):
        calls.append("attempt")
        if len(calls) == 1:
            raise RuntimeError("transient")
        return "2"

    def wait(delay):
        assert limiter.acquire(blocking=False), "retry backoff retained a campaign slot"
        limiter.release()

    monkeypatch.setattr(module.time, "sleep", wait)
    assert retry.dispatch([task], solve)[0]["success"]
    assert calls == ["attempt", "attempt"]
    assert limiter.acquire(blocking=False)
    limiter.release()


def test_cancellation_stops_waiting_attempt_without_leaking_slot():
    limiter = threading.BoundedSemaphore(1)
    cancel = threading.Event()
    dispatcher = TaskDispatcher(cancel_event=cancel, attempt_limiter=limiter)
    limiter.acquire()
    called = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            dispatcher._solve_with_retry, "waiting", lambda task: called.append(task)
        )
        cancel.set()
        with pytest.raises(RuntimeError, match="cancelled"):
            future.result(timeout=2)
    assert not called
    limiter.release()
    assert limiter.acquire(blocking=False)
    limiter.release()


def test_unknown_population_is_reported_without_loading_data(tmp_path):
    raw = manifest(tmp_path)
    raw["defaults"]["data"] = {"name": "aime", "config": {"dataset": "unresolved"}}
    plan = plan_campaign(raw)
    assert plan.summary()["expected_samples"] is None
    assert len(plan.summary()["unresolved_task_sets"]) == 4


def test_preparation_observation_flags_do_not_change_semantic_identity(tmp_path):
    raw = manifest(tmp_path)
    config = raw["variants"][0]["agent"]["config"]
    config["prepared_runtime"] = {
        "image": "sha256:fixed",
        "reused": False,
        "installed": True,
        "preparation_seconds": 10.0,
    }
    before = plan_campaign(raw).runs[0].configuration_digest
    config["prepared_runtime"].update(
        reused=True, installed=False, preparation_seconds=0.1
    )
    assert plan_campaign(raw).runs[0].configuration_digest == before
    config["prepared_runtime"]["image"] = "sha256:changed"
    assert plan_campaign(raw).runs[0].configuration_digest != before


def test_stateful_memory_retains_stricter_per_run_limit(tmp_path, harnesses):
    raw = manifest(tmp_path, tasks=3, samples=2)
    raw["variants"] = raw["variants"][:1]
    raw["variants"][0]["agent"]["config"].update(
        memory_scope="cross_task", persistent_memory=True
    )
    raw["max_concurrent_attempts"] = 4
    summary = plan_campaign(raw).run()[0]
    assert summary.valid_scored == 6
    assert not summary.samples_independent
    assert harnesses["peak"] == 1


def test_interrupted_campaign_only_executes_unresolved_samples(
    tmp_path, harnesses, monkeypatch
):
    from alphadiana.workflows.setup.components import AgentRegistry

    raw = manifest(tmp_path, tasks=3)
    raw["variants"] = raw["variants"][:1]
    raw["defaults"]["max_concurrent"] = 1
    plan = plan_campaign(raw)
    cancel = threading.Event()
    subject = AgentRegistry.get("campaign_fixture_a")
    solve = subject.solve

    def stop_after_one(self, *args, **kwargs):
        answer = solve(self, *args, **kwargs)
        cancel.set()
        return answer

    monkeypatch.setattr(subject, "solve", stop_after_one)
    summary = plan.run(cancel_event=cancel)[0]
    assert summary.valid_scored == 1 and summary.missing_samples == 2
    monkeypatch.setattr(subject, "solve", solve)
    assert plan.run()[0].valid_scored == 3
    assert harnesses["calls"] == 3
    records = plan.artifacts()[0].records(latest=False)
    assert len(records) == 3
    assert len({(row["task_id"], row["sample_index"]) for row in records}) == 3


def test_tampered_frozen_population_is_rejected(tmp_path):
    plan = plan_campaign(manifest(tmp_path))
    path = tmp_path / "frozen.json"
    plan.save(path)
    raw = json.loads(path.read_text())
    raw["runs"][0]["expected_task_ids"] = ["incorrect"]
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="population"):
        CampaignPlan.load(path)
