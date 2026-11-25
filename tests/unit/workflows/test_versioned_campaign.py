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


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("credential_before", ["fixture-credential-before", "redacted"])
def test_frozen_pi_campaign_resumes_after_github_token_rotation(
    tmp_path, monkeypatch, partial, credential_before
):
    import sys
    from alphadiana.harness.pi.agent import PiAgent
    from alphadiana.harness._native.configuration import validate_config

    config = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture-model",
        "api_base": "http://127.0.0.1:1/v1",
        "tool_session": {
            "server": {
                "command": sys.executable,
                "env": {"GITHUB_TOKEN": "${GITHUB_TOKEN}"},
            },
            "tool_ids": ["echo"],
            "max_calls": 1,
        },
    }
    validate_config(config, harness="pi", check_candidate=False)
    raw = manifest(tmp_path, tasks=3)
    raw["defaults"]["max_concurrent"] = 1
    raw["variants"] = [
        {"agent": {"name": "pi", "version": "fixture-v1", "config": config}}
    ]
    monkeypatch.setenv("GITHUB_TOKEN", credential_before)
    plan = plan_campaign(raw)
    frozen = tmp_path / "frozen.json"
    plan.save(frozen)
    cancel = threading.Event()
    calls = []

    def setup(self, values):
        self.config = copy.deepcopy(values)

    def solve(self, task, sandbox=None):
        calls.append(task.task_id)
        if partial and len(calls) == 1:
            cancel.set()
        return AgentResponse(answer="2")

    monkeypatch.setattr(PiAgent, "setup", setup)
    monkeypatch.setattr(PiAgent, "solve", solve)
    monkeypatch.setattr(PiAgent, "teardown", lambda self: None)
    first = plan.run(cancel_event=cancel)[0]
    assert first.valid_scored == (1 if partial else 3)
    monkeypatch.setenv("GITHUB_TOKEN", "fixture-credential-after")
    resumed = CampaignPlan.load(frozen)
    assert resumed.run()[0].valid_scored == 3
    assert len(calls) == 3
    assert credential_before not in frozen.read_text()
    assert "fixture-credential-after" not in frozen.read_text()


@pytest.mark.parametrize("partial", [False, True])
def test_single_run_pi_refuses_hash_only_identity_and_reuses_structured_settings(
    tmp_path, monkeypatch, partial
):
    from alphadiana.harness.pi.agent import PiAgent
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.runner import Runner

    settings = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture-model",
        "api_base": "http://127.0.0.1:1/v1",
        "tool_session": {
            "server": {
                "command": "/bin/true",
                "env": {"GITHUB_TOKEN": "fixture-before"},
            },
            "tool_ids": ["echo"],
            "max_calls": 1,
        },
    }
    # Identity captured from published main 5441192 for these exact settings.
    legacy = "sha256:982fbc0cd174adfb9587f33546bb813abde86df37154afdbfd78dcbf86fd9cb8"
    config = ExperimentConfig(
        agent_name="pi",
        agent_version="fixture-v1",
        agent_config=settings,
        benchmark_name="custom",
        benchmark_config={
            "problems": [
                {"id": f"t{i}", "problem": "1+1?", "answer": "2"} for i in range(3)
            ]
        },
        scorer_name="numeric",
        run_id="legacy-pi",
        output_dir=str(tmp_path),
        max_concurrent=1,
        task_retries=0,
    )
    calls, cancel = [], threading.Event()

    def setup(self, values):
        self.config = copy.deepcopy(values)

    def solve(self, task, sandbox=None):
        calls.append(task.task_id)
        if partial and len(calls) == 1:
            cancel.set()
        return AgentResponse(answer="2")

    monkeypatch.setattr(PiAgent, "setup", setup)
    monkeypatch.setattr(PiAgent, "solve", solve)
    monkeypatch.setattr(PiAgent, "teardown", lambda self: None)

    def run(event=None):
        owner = Runner(config, cancel_event=event)
        try:
            owner.setup()
            return owner.run()
        finally:
            owner.teardown()

    current_identity = PiAgent.execution_identity
    monkeypatch.setattr(PiAgent, "execution_identity", lambda self: legacy)
    assert run(cancel).valid_scored == (1 if partial else 3)
    monkeypatch.setattr(PiAgent, "execution_identity", current_identity)
    previous_calls = len(calls)
    with pytest.raises(ValueError, match="runtime identity changed"):
        run()
    assert len(calls) == previous_calls
    config.run_id = "structured-pi"
    assert run().valid_scored == 3
    assert run().valid_scored == 3
    assert len(calls) == previous_calls + 3
    config.agent_config["model"] = "changed-model"
    with pytest.raises(ValueError, match="runtime identity changed"):
        run()
    assert len(calls) == previous_calls + 3


def test_credential_classification_preserves_semantic_token_settings():
    from alphadiana.results.store import _looks_sensitive_key

    assert _looks_sensitive_key("GITHUB_TOKEN", environment=True)
    assert _looks_sensitive_key("provider_token", environment=True)
    assert not _looks_sensitive_key("eos_token")
    assert not _looks_sensitive_key("max_tokens")


@pytest.mark.parametrize("partial", [False, True])
def test_perturbhd_campaign_resume_uses_campaign_pi_identity(
    tmp_path, monkeypatch, partial
):
    import sys
    from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
    from alphadiana.harness.pi.agent import PiAgent
    from alphadiana.results.store import ResultStore
    from alphadiana.scorer.base import ScoreResult
    from alphadiana.testing.bio_pi_fixture import create_fixture
    from alphadiana.benchmarks.perturbhd.resume import validate_perturbhd_resume
    from alphadiana.workflows.runner import Runner

    fixture = create_fixture(tmp_path / "bio-fixture", grants=("echo",))
    raw = manifest(tmp_path, samples=2)
    raw["defaults"]["data"] = {
        "name": "perturbhd",
        "config": {"manifest": fixture["manifest"]},
    }
    raw["defaults"]["scorer"] = {
        "name": "perturbhd",
        "config": {"allow_constructed_fixtures": True},
    }
    raw["variants"] = [
        {
            "agent": {
                "name": "pi",
                "version": "pi-mcp-v1",
                "config": {
                    "image": "sha256:" + "a" * 64,
                    "model": "fixture-model",
                    "api_base": "http://127.0.0.1:1/v1",
                    "tool_session": {
                        "server": {
                            "command": sys.executable,
                            "env": {"GITHUB_TOKEN": "${GITHUB_TOKEN}"},
                        },
                        "tool_ids": ["echo"],
                        "max_calls": 1,
                    },
                },
            }
        }
    ]
    monkeypatch.setenv("GITHUB_TOKEN", "fixture-before")
    plan = plan_campaign(raw)
    frozen = tmp_path / "frozen-bio.json"
    plan.save(frozen)
    config = plan.runs[0].configuration()
    task = PerturbHDBenchmark().load_tasks(config.benchmark_config)[0]
    store = ResultStore(
        config.output_dir, config.run_id, run_metadata={"scorer_name": "perturbhd"}
    )
    # Construct committed checkpoint fixtures; this test exercises admission,
    # without invoking scientific evaluation or an external predictor.
    scored_labels = tmp_path / "scored-labels.json"
    scored_labels.write_bytes((fixture["root"] / "private/labels.json").read_bytes())
    for sample in range(1 if partial else 2):
        store.append(
            task,
            AgentResponse(answer="fixture"),
            ScoreResult(
                score=1, correct=True, expected="fixture", predicted="fixture",
                metadata={"fixture_label_reference": str(scored_labels)},
            ),
            sample_index=sample,
        )
    store.save_manifest(
        {
            "benchmark_name": "perturbhd",
            "agent_name": "pi",
            "agent_version": "pi-mcp-v1",
            "agent_identity": PiAgent.configuration_identity(
                config.agent_config, environment_credentials=True
            ),
            "task_metadata_by_id": {task.task_id: task.metadata},
        }
    )
    assert store.completed_task_ids(scorer_name="perturbhd") == {task.task_id}
    monkeypatch.setattr(
        PiAgent,
        "setup",
        lambda self, values: setattr(self, "config", copy.deepcopy(values)),
    )
    monkeypatch.setattr(PiAgent, "teardown", lambda self: None)
    for credential in ("fixture-before", "fixture-after"):
        monkeypatch.setenv("GITHUB_TOKEN", credential)
        current = CampaignPlan.load(frozen).runs[0].configuration()
        assert validate_perturbhd_resume(current) == []
        owner = Runner(current)
        try:
            owner.setup()
        finally:
            owner.teardown()
    current.agent_config["model"] = "changed-model"
    assert any(
        "configuration changed" in error for error in validate_perturbhd_resume(current)
    )


def test_tampered_frozen_population_is_rejected(tmp_path):
    plan = plan_campaign(manifest(tmp_path))
    path = tmp_path / "frozen.json"
    plan.save(path)
    raw = json.loads(path.read_text())
    raw["runs"][0]["expected_task_ids"] = ["incorrect"]
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="population"):
        CampaignPlan.load(path)


@pytest.mark.parametrize(
    "credential_name",
    ["OPENCLAW_GATEWAY_TOKEN", "SERVICE_ACCESS_TOKEN", "SERVICE_BEARER_TOKEN"],
)
def test_gateway_token_references_survive_rotation_and_save(
    tmp_path, monkeypatch, credential_name
):
    raw = manifest(tmp_path)
    config = raw["variants"][0]["agent"]["config"]
    config["env"] = {credential_name: "${CAMPAIGN_GATEWAY}"}
    monkeypatch.setenv("CAMPAIGN_GATEWAY", "private-gateway-one")
    first = plan_campaign(raw)
    path = tmp_path / "frozen.json"
    first.save(path)
    assert "private-gateway-one" not in path.read_text()
    monkeypatch.setenv("CAMPAIGN_GATEWAY", "private-gateway-two")
    assert first.summary() == plan_campaign(raw).summary()
    loaded = CampaignPlan.load(path)
    assert (
        loaded.runs[0].configuration().agent_config["env"][credential_name]
        == "private-gateway-two"
    )
    config["env"][credential_name] = "literal-secret"
    with pytest.raises(ValueError, match="environment reference"):
        plan_campaign(raw)


def test_foreign_rock_ownership_blocks_all_campaign_variants(
    tmp_path, harnesses, monkeypatch
):
    from types import SimpleNamespace
    from alphadiana import command_api

    checks = []
    blocked = SimpleNamespace(
        service_failures={}, ownership_failures={"admin": "foreign checkout"}
    )

    def check(config):
        checks.append(config.run_id)
        return blocked

    monkeypatch.setattr(command_api, "check_runtime", check)
    plan = plan_campaign(manifest(tmp_path))
    with pytest.raises(command_api.RuntimePreflightError):
        plan.run()
    assert checks and harnesses["calls"] == 0
    assert not (tmp_path / "results").exists()


def test_swe_selectors_bind_to_actual_loader_identity(tmp_path):
    from alphadiana.benchmarks.swe_bench.benchmark import SWEBenchBenchmark
    from alphadiana.workflows.campaign import bind_campaign_run

    raw = manifest(tmp_path)
    raw["defaults"]["data"] = {
        "name": "swe_bench",
        "config": {"task_ids": ["django__django-11790"]},
    }
    plan = plan_campaign(raw)
    assert plan.summary()["expected_samples"] is None
    task = SWEBenchBenchmark()._build_task(
        idx=0,
        item={
            "instance_id": "django__django-11790",
            "repo": "django/django",
            "base_commit": "fixed",
            "problem_statement": "Fix this bug",
            "patch": "expected",
        },
        dataset_path="fixture",
        include_hints=False,
    )
    assert task.task_id == "swe_django__django-11790"
    bind_campaign_run(plan.runs[0].configuration(), [task], {"image": "fixed"})


def test_prompt_and_skill_contents_are_frozen_before_execution(tmp_path, monkeypatch):
    from alphadiana.workflows.setup.components import (
        AgentRegistry,
        register_builtin_components,
    )
    from pathlib import Path

    register_builtin_components()
    prompt = tmp_path / "subject.md"
    prompt.write_text("Original prompt")
    skills = tmp_path / "skills"
    skills.mkdir()
    (skills / "SKILL.md").write_text("Original skill")
    (skills / "token").write_text("Opaque skill data")
    raw = manifest(tmp_path)
    raw["variants"] = raw["variants"][:1]
    raw["variants"][0]["agent"]["config"].update(
        agent_md_path=str(prompt), skill_folder=str(skills)
    )
    raw["defaults"]["max_concurrent"] = 1
    seen = []
    cancel = threading.Event()
    stop = [True]

    class Subject(Agent):
        def setup(self, config):
            assert (
                Path(config["skill_folder"]) / "token"
            ).read_text() == "Opaque skill data"
            seen.append(
                (
                    config["agent_md_content"],
                    (Path(config["skill_folder"]) / "SKILL.md").read_text(),
                )
            )

        def solve(self, task, sandbox=None):
            if stop[0]:
                cancel.set()
            return AgentResponse(answer="2")

    monkeypatch.setitem(AgentRegistry._registry, "campaign_fixture_a", Subject)
    plan = plan_campaign(raw)
    path = tmp_path / "plan.json"
    plan.save(path)
    prompt.write_text("Changed prompt")
    (skills / "SKILL.md").write_text("Changed skill")
    changed = plan_campaign(raw)
    assert changed.runs[0].configuration_digest != plan.runs[0].configuration_digest
    frozen = CampaignPlan.load(path)
    assert frozen.run(cancel_event=cancel)[0].valid_scored == 1
    stop[0] = False
    assert frozen.run()[0].valid_scored == 2
    assert frozen.run()[0].valid_scored == 2
    assert seen == [("Original prompt", "Original skill")] * 3
    input_root = tmp_path / "results" / frozen.runs[0].run_id / "campaign-inputs"
    assert list(input_root.iterdir()) == []


@pytest.mark.parametrize("supplied", [None, ""])
def test_nested_implicit_api_key_keeps_its_environment_authority(
    tmp_path, monkeypatch, supplied
):
    monkeypatch.setenv("OPENAI_API_KEY", "private-injected-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://fixture/v1")
    monkeypatch.setenv("OPENAI_MODEL_NAME", "fixture-model")
    raw = manifest(tmp_path)
    raw["variants"] = [
        {
            "agent": {
                "name": "swebench_docker",
                "version": "v1",
                "config": {"agent_type": "opencode"},
            }
        }
    ]
    if supplied is not None:
        raw["variants"][0]["agent"]["config"]["env"] = {"OPENAI_API_KEY": supplied}
    plan = plan_campaign(raw)
    frozen = tmp_path / "frozen.json"
    plan.save(frozen)
    assert "private-injected-key" not in frozen.read_text()
    assert "${OPENAI_API_KEY}" in frozen.read_text()
    monkeypatch.setenv("OPENAI_API_KEY", "rotated-injected-key")
    assert plan.summary() == plan_campaign(raw).summary()
    assert (
        CampaignPlan.load(frozen)
        .runs[0]
        .configuration()
        .agent_config["env"]["OPENAI_API_KEY"]
        == "rotated-injected-key"
    )


def test_campaign_capacity_bounds_eager_sandbox_pool(tmp_path, harnesses, monkeypatch):
    from types import SimpleNamespace
    from alphadiana.harness.environments.registry import SandboxRegistry

    starts = []
    closes = []

    class Sandbox:
        def setup(self, config):
            pass

        def teardown(self):
            pass

        def create_session(self):
            ident = str(len(starts))
            starts.append(ident)
            return SimpleNamespace(
                sandbox_id=ident,
                metadata=lambda: {},
                reset=lambda: None,
                close=lambda: closes.append(ident),
            )

    monkeypatch.setitem(SandboxRegistry._registry, "campaign_pool_fixture", Sandbox)
    raw = manifest(tmp_path, tasks=4)
    raw["variants"] = raw["variants"][:1]
    raw["defaults"].update(max_concurrent=64, env={"name": "campaign_pool_fixture"})
    summary = plan_campaign(raw).run()[0]
    assert summary.valid_scored == 4
    assert len(starts) == len(closes) == 2


def test_cancelled_campaign_never_sets_up_queued_variants(
    tmp_path, harnesses, monkeypatch
):
    from alphadiana.workflows.setup.components import AgentRegistry

    raw = manifest(tmp_path, tasks=1)
    raw["max_concurrent_attempts"] = 1
    plan = plan_campaign(raw)
    cancel = threading.Event()
    subject = AgentRegistry.get("campaign_fixture_a")
    solve = subject.solve

    def stop(self, *args, **kwargs):
        answer = solve(self, *args, **kwargs)
        cancel.set()
        return answer

    monkeypatch.setattr(subject, "solve", stop)
    summaries = plan.run(cancel_event=cancel)
    assert summaries[0].valid_scored == 1
    assert summaries[1:] == [None] * 3
    assert harnesses["calls"] == harnesses["closed"] == 1
    raw["defaults"]["output_dir"] = str(tmp_path / "cancelled-results")
    assert plan_campaign(raw).run(cancel_event=cancel) == [None] * 4
    assert not (tmp_path / "cancelled-results").exists()


def test_terminal_selectors_bind_actual_ordered_loader_population(tmp_path):
    from alphadiana.benchmarks.terminal_bench2.benchmark import TerminalBench2Benchmark
    from alphadiana.workflows.campaign import bind_campaign_run

    tasks_dir = tmp_path / "tasks"
    for name in ["z", "a"]:
        directory = tasks_dir / name
        directory.mkdir(parents=True)
        (directory / "instruction.md").write_text("Reply with two")
    raw = manifest(tmp_path)
    selected = {
        "tasks_dir": str(tasks_dir),
        "task_ids": ["z", "a"],
        "harbor_task_index": True,
    }
    raw["defaults"]["data"] = {"name": "terminal_bench2", "config": selected}
    plan = plan_campaign(raw)
    tasks = TerminalBench2Benchmark().load_tasks(selected)
    assert [task.task_id for task in tasks] == ["tb2_a", "tb2_z"]
    assert plan.summary()["expected_samples"] is None
    bind_campaign_run(plan.runs[0].configuration(), tasks, {"image": "fixed"})


def test_judge_public_defaults_are_frozen_across_partial_resume(
    tmp_path, harnesses, monkeypatch
):
    from alphadiana.scorer.llm_judge import LLMJudgeScorer

    monkeypatch.setenv("OPENAI_MODEL", "judge-v1")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://judge-fixture/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "private-judge-key")
    raw = manifest(tmp_path)
    raw["variants"] = raw["variants"][:1]
    raw["defaults"].update(max_concurrent=1, scorer={"name": "llm_judge"})
    plan = plan_campaign(raw)
    frozen = tmp_path / "judge-plan.json"
    plan.save(frozen)
    assert "private-judge-key" not in frozen.read_text()
    assert "${OPENAI_API_KEY}" in frozen.read_text()
    models = []
    cancel = threading.Event()
    stop = [True]

    def judge(self, *args):
        models.append(self._judge_model)
        if stop[0]:
            cancel.set()
        return {"correct": True, "rationale": "fixture"}

    monkeypatch.setattr(LLMJudgeScorer, "_call_llm", judge)
    monkeypatch.setenv("OPENAI_MODEL", "judge-v2")
    monkeypatch.setenv("OPENAI_API_KEY", "rotated-key")
    saved = CampaignPlan.load(frozen)
    assert saved.run(cancel_event=cancel)[0].valid_scored == 1
    stop[0] = False
    assert saved.run()[0].valid_scored == 2
    assert saved.run()[0].valid_scored == 2
    assert models == ["judge-v1", "judge-v1"]
    assert (
        plan_campaign(raw).runs[0].configuration_digest
        != saved.runs[0].configuration_digest
    )


def test_judge_planning_does_not_require_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "judge-v1")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://judge-fixture/v1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    raw = manifest(tmp_path)
    raw["defaults"]["scorer"] = {"name": "llm_judge"}
    plan = plan_campaign(raw)
    assert plan.runs[0].configuration().scorer_config["judge_model"] == "judge-v1"
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("interrupted", [False, True])
def test_terminal_verifier_drift_refuses_complete_and_partial_resume(
    tmp_path, harnesses, monkeypatch, interrupted
):
    from alphadiana.workflows.setup.components import AgentRegistry

    root = tmp_path / "tasks"
    for name in ["one", "two"]:
        directory = root / name
        (directory / "tests").mkdir(parents=True)
        (directory / "tests" / "test.sh").write_text("exit 0")
        (directory / "instruction.md").write_text("Return two")
        (directory / "task.toml").write_text(
            '[environment]\ndocker_image="fixture:fixed"\n'
        )
    raw = manifest(tmp_path)
    raw["variants"] = raw["variants"][:1]
    # Exercise the real benchmark, while the constructed agent avoids containers.
    raw["defaults"].update(
        max_concurrent=1,
        data={"name": "terminal_bench2", "config": {"tasks_dir": str(root)}},
    )
    subject = AgentRegistry.get("campaign_fixture_a")
    solve = subject.solve
    cancel = threading.Event()

    def stop(self, *args, **kwargs):
        response = solve(self, *args, **kwargs)
        # Constructed verifier evidence keeps this admission/recovery fixture
        # separate from the real container verifier's qualification suite.
        response.answer = "1"
        response.metadata.update(verifier_status="ok", reward=1)
        if interrupted:
            cancel.set()
        return response

    monkeypatch.setattr(subject, "solve", stop)
    plan = plan_campaign(raw)
    first = plan.run(cancel_event=cancel)[0] if interrupted else plan.run()[0]
    assert first.valid_scored == (1 if interrupted else 2)
    monkeypatch.setattr(subject, "solve", solve)
    before = harnesses["calls"]
    (root / "one" / "tests" / "test.sh").write_text("exit 1")
    assert plan.run() == [None]
    assert harnesses["calls"] == before


def test_campaign_bounds_aggregate_sandbox_allocation(tmp_path, harnesses, monkeypatch):
    from types import SimpleNamespace
    from alphadiana.harness.environments.registry import SandboxRegistry

    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    class Sandbox:
        def setup(self, config):
            pass

        def teardown(self):
            pass

        def create_session(self):
            with lock:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])

            def close():
                with lock:
                    state["active"] -= 1

            return SimpleNamespace(
                sandbox_id="fixture",
                metadata=lambda: {},
                reset=lambda: None,
                close=close,
            )

    monkeypatch.setitem(SandboxRegistry._registry, "aggregate_pool_fixture", Sandbox)
    raw = manifest(tmp_path, tasks=4)
    raw["defaults"].update(max_concurrent=16, env={"name": "aggregate_pool_fixture"})
    raw["max_concurrent_attempts"] = 4
    assert all(summary.valid_scored == 4 for summary in plan_campaign(raw).run())
    assert state["peak"] <= 4 and state["active"] == 0


def test_semantic_token_settings_remain_frozen_inputs(tmp_path):
    raw = manifest(tmp_path)
    raw["variants"][0]["agent"]["config"]["eos_token"] = "END"
    before = plan_campaign(raw)
    assert before.runs[0].configuration().agent_config["eos_token"] == "END"
    raw["variants"][0]["agent"]["config"]["eos_token"] = "STOP"
    assert (
        plan_campaign(raw).runs[0].configuration_digest
        != before.runs[0].configuration_digest
    )
