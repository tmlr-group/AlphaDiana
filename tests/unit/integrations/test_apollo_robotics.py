"""Constructed adapter contracts, not simulator/model acceptance."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.robotics.benchmark import LiberoProBenchmark
from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.integrations.apollo import robotics_worker as worker
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator


@pytest.fixture
def paired(tmp_path):
    task = LiberoProBenchmark().load_tasks(
        {
            "suites": ["libero_spatial_task"],
            "task_indices": [7],
            "seed": 2,
            "initial_state_start": 2,
            "extra_episode_steps": 1000,
        }
    )[0]
    task.ground_truth = "evaluator-private-answer"
    task.metadata["private_test"] = "not-an-execution-input"
    task.metadata.update(
        execution_id="a" * 32,
        _lifecycle_path=str(tmp_path / "run/lifecycle/task.jsonl"),
    )
    expected = adapter.expected_episode(task)
    episode = {
        "suite": expected["suite"],
        "task_index": expected["task_index"],
        "reset_seed": 2,
        "initial_state_index": 2,
        "rollout_index": 2,
        "policy_horizon": 1220,
        "settling_steps": 10,
        "prediction_horizon": 10,
        "replan_steps": 5,
        "task": {
            "benchmark": "liberopro",
            "backend_metadata": {
                "task_name": expected["task_name"],
                "asset_bddl_sha256": expected["asset_sha256"]["bddl"],
                "asset_init_states_sha256": expected["asset_sha256"]["init_states"],
            },
        },
    }
    config = tmp_path / "case.yaml"
    config.write_text("# constructed configuration\n")
    settings = {
        "python_executable": sys.executable,
        "config_paths": {task.task_id: str(config)},
        "timeout": 3,
    }
    return task, episode, config, settings


def test_only_protocol_inputs_cross_worker_boundary(paired):
    task, episode, _, _ = paired
    expected = adapter.expected_episode(task)
    assert "ground_truth" not in expected and "private_test" not in expected
    assert task.ground_truth not in json.dumps(expected)
    worker.check_episode(expected, episode)


@pytest.mark.parametrize(
    "key,value",
    [
        ("suite", "libero_spatial_swap"),
        ("task_index", 9),
        ("reset_seed", 1),
        ("initial_state_index", 0),
        ("rollout_index", 0),
        ("policy_horizon", 220),
        ("prediction_horizon", 50),
        ("replan_steps", 10),
        ("settling_steps", 0),
        ("reset_seed", 2.0),
    ],
)
def test_wrong_plan_identity_is_refused(paired, key, value):
    task, episode, _, _ = paired
    episode[key] = value
    with pytest.raises(ValueError, match=key):
        worker.check_episode(adapter.expected_episode(task), episode)


@pytest.mark.parametrize(
    "key", ["task_name", "asset_bddl_sha256", "asset_init_states_sha256"]
)
def test_wrong_task_or_assets_are_refused(paired, key):
    task, episode, _, _ = paired
    episode["task"]["backend_metadata"][key] = "changed"
    with pytest.raises(ValueError):
        worker.check_episode(adapter.expected_episode(task), episode)


@pytest.mark.parametrize(
    "key,value", [("seed", True), ("horizon", True), ("initial_state_start", 50)]
)
def test_malformed_task_fails_before_dispatch(paired, key, value):
    task, _, _, _ = paired
    task.metadata["robotics"][key] = value
    with pytest.raises(ValueError):
        adapter.expected_episode(task)


def provider_readback(monkeypatch, episode, *, correct=False):
    import alphaapollo.workflows.robotics as api

    projection = SimpleNamespace(
        correct=correct,
        validity="VALID",
        error=None,
        episode_id="fixture-episode",
        policy_steps=1220,
        terminal_reason="policy_horizon",
    )
    record = SimpleNamespace(
        metrics_evidence_status="complete", prompt_tokens=9, completion_tokens=2
    )
    readback = SimpleNamespace(rejection=None, projection=projection, record=record)
    manifest = {
        "method": {"driver": "agent"},
        "backend": {"type": "libero"},
        "evaluator": {"identity": "constructed-runtime"},
    }
    plan = {"entries": [{"episode": episode}], "run_manifest_digest": "f" * 64}
    monkeypatch.setattr(
        api, "read_robotics_episode_plan", lambda root: (manifest, plan)
    )
    monkeypatch.setattr(api, "read_episode", lambda *args, **kwargs: readback)
    return readback, manifest, plan


def test_valid_native_failure_is_retained_and_can_be_rescored(paired, monkeypatch):
    task, episode, _, settings = paired
    readback, _, _ = provider_readback(monkeypatch, episode)
    seen = []

    def execute(argv, **kwargs):
        request = json.loads(Path(argv[-1]).read_text())
        seen.append((argv, kwargs, request))
        root = Path(request["output_root"])
        root.mkdir()
        (root / "episode_plan.json").write_text("constructed fixture")

    monkeypatch.setattr(adapter, "run_native", execute)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    response = agent.solve(task)
    assert response.answer is False
    assert response.token_usage == {"prompt_tokens": 9, "completion_tokens": 2}
    assert seen[0][0][1] == "-I" and seen[0][1]["timeout"] == 3
    marker = seen[0][1]["env"]["ALPHADIANA_PROCESS_INVOCATION"]
    assert len(marker) == 32 and response.metadata["process_invocation"] == marker
    assert "evaluator-private-answer" not in json.dumps(seen[0][2])
    scorer = adapter.ApolloRoboticsScorer()
    assert scorer.score(task, response).score == 0
    response.answer = True
    with pytest.raises(ValueError, match="differs"):
        scorer.score(task, response)
    response.answer = False
    record = {"task_id": task.task_id, "metadata": response.metadata}
    artifacts = SimpleNamespace(
        records=lambda: [record],
        file=lambda row, key: Path("/relocated/execution/episode_plan.json"),
    )
    assert scorer.rescore(task, response, artifacts=artifacts).predicted is False
    assert len(seen) == 1, "Scoring and rereading must never regenerate"


@pytest.mark.parametrize("capture_failure", [False, True])
def test_timeout_retains_partial_evidence_and_no_native_score(
    paired, monkeypatch, capture_failure
):
    task, _, _, settings = paired

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("constructed worker", 3)

    monkeypatch.setattr(adapter, "run_native", timeout)
    if capture_failure:

        def unreadable(*args):
            raise PermissionError("constructed artifact read failure")

        monkeypatch.setattr(Path, "rglob", unreadable)
    agent = adapter.ApolloRoboticsAgent()
    agent.setup(settings)
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as error:
        agent.solve(task)
    response = error.value.partial_response
    assert response.answer is None
    assert error.value.error_type == "timeout"
    if capture_failure:
        assert (
            "constructed artifact read failure"
            in response.metadata["artifact_capture_error"]
        )
    else:
        assert "apollo_request.json" in response.artifact_manifest["files"]
    with pytest.raises(ValueError, match="Missing"):
        adapter.ApolloRoboticsScorer().score(task, response)


@pytest.mark.parametrize(
    "invalid",
    ["fake-driver", "fake-backend", "rejection", "invalid", "missing", "memory"],
)
def test_unverified_evidence_cannot_be_scored(paired, monkeypatch, invalid):
    task, episode, _, _ = paired
    readback, manifest, _ = provider_readback(monkeypatch, episode)
    if invalid == "fake-driver":
        manifest["method"]["driver"] = "fake"
    elif invalid == "fake-backend":
        manifest["backend"]["type"] = "fake"
    elif invalid == "rejection":
        readback.rejection = "digest mismatch"
    elif invalid == "invalid":
        readback.projection.validity = "SYSTEM_INVALID"
    elif invalid == "missing":
        readback.projection = None
    else:
        manifest["method"]["memory"] = {"enabled": True}
    with pytest.raises(ValueError):
        adapter.verified_episode(task, Path("constructed"))


def test_worker_calls_public_execution_only_after_plan_admission(
    paired, monkeypatch, tmp_path
):
    import alphaapollo.workflows.robotics as api
    import alphaapollo.workflows.data as data

    task, episode, path, _ = paired
    config = SimpleNamespace(
        driver=SimpleNamespace(type="agent"),
        memory=None,
        workflow=None,
        execution=SimpleNamespace(resume=False, concurrency=1),
    )
    calls = []
    monkeypatch.setattr(api, "load_configured_robotics", lambda path: config)
    monkeypatch.setattr(
        api,
        "build_robotics_episode_plan",
        lambda *a, **kw: [SimpleNamespace(to_dict=lambda: episode)],
    )
    monkeypatch.setattr(
        data, "load_prepared_inputs", lambda config: ["constructed-input"]
    )
    monkeypatch.setattr(
        api, "run_robotics_evaluation", lambda *a, **kw: calls.append(kw)
    )
    request = {
        "config_path": str(path),
        "config_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "expected": adapter.expected_episode(task),
        "output_root": str(tmp_path / "result"),
    }
    worker.execute(request)
    assert calls == [
        {
            "inputs": ["constructed-input"],
            "workdir": tmp_path / "result",
            "resume": False,
        }
    ]
    episode["reset_seed"] = 0
    with pytest.raises(ValueError, match="reset_seed"):
        worker.execute(request)
    assert len(calls) == 1
    path.write_text("changed after dispatch")
    with pytest.raises(ValueError, match="changed"):
        worker.execute(request)
    assert len(calls) == 1


def test_config_pairing_keeps_text_adapter_out_of_robotics(paired, tmp_path):
    _, _, _, settings = paired
    config = ExperimentConfig(
        agent_name="apollo_robotics",
        agent_version="robotics-api.v1",
        agent_config=settings,
        benchmark_name="liberopro",
        benchmark_config={},
        scorer_name="apollo_robotics_episode",
        redo_all=True,
        task_retries=0,
        output_dir=str(tmp_path / "results"),
    )
    assert ConfigValidator().validate(config) == []
    config.scorer_name = "native_episode"
    assert any(
        "apollo_robotics_episode" in e for e in ConfigValidator().validate(config)
    )
    config.agent_name = "apollo"
    assert any("must use agent" in e for e in ConfigValidator().validate(config))
