"""Constructed CPU contracts; these do not establish simulator/model parity."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from alphadiana.harness.direct_vla import native, worker


@pytest.fixture
def request_payload(tmp_path):
    return {
        "task_id": "liberopro:libero_spatial_lan:0",
        "episode": {
            "benchmark": "liberopro",
            "suite": "libero_spatial_lan",
            "task_name": "pick_up_the_bowl",
            "task_index": 0,
            "horizon": 220,
            "seed": 7,
            "episode_index": 0,
        },
        "policy": {
            "host": "localhost",
            "port": 8000,
            "checkpoint": "fixture-checkpoint",
            "runtime_version": "fixture-runtime",
            "replan_steps": 5,
        },
        "record_dir": str(tmp_path / "episode"),
    }


def install_runtime(
    monkeypatch, *, succeed_at=2, actions=None, cleanup_error=False, infer_error=False
):
    class Environment:
        def __init__(self):
            self.count = 0
            self.closed = False

        def start(self, record_settling=None):
            pass

        def observe(self):
            return {"fixture": True}

        def step(self, action):
            self.count += 1
            return self.count == succeed_at

        def close(self):
            self.closed = True
            if cleanup_error:
                raise RuntimeError("renderer failed to close")

    class Policy:
        metadata = {"fixture": "constructed"}

        def __init__(self):
            self.closed = False

        def infer(self, inputs):
            if infer_error:
                raise RuntimeError("service disconnected")
            return {"actions": np.zeros((10, 7)) if actions is None else actions}

        def close(self):
            self.closed = True

    environment, policy = Environment(), Policy()
    monkeypatch.setattr(native, "create_episode", lambda episode: environment)
    monkeypatch.setattr(native, "create_policy", lambda config: policy)
    monkeypatch.setattr(
        native,
        "prepare_policy_inputs",
        lambda obs, benchmark: {
            "observation/state": np.zeros(8),
            "prompt": "fixture instruction",
        },
    )
    return environment, policy


def test_success_stops_inside_chunk_and_retains_inputs_predictions_actions(
    monkeypatch, request_payload
):
    environment, policy = install_runtime(monkeypatch)
    result = worker.run_request(request_payload)
    assert result["completed"] is True
    assert result["success"] is True
    assert result["stop_reason"] == "native_success"
    assert (result["action_count"], result["inference_count"]) == (2, 1)
    assert environment.closed and policy.closed
    assert result["policy"]["checkpoint_verified"] is False
    events = [json.loads(line) for line in open(result["evidence_files"]["trace"])]
    attempts = [item for item in events if item["event"] == "action_attempt"]
    assert [item["action_index"] for item in attempts] == [1, 2]
    assert attempts[0]["action"] == [0.0] * 7
    with np.load(result["evidence_files"]["input_0001"], allow_pickle=False) as inputs:
        assert inputs["prompt"].item() == "fixture instruction"
    assert np.load(
        result["evidence_files"]["prediction_0001"], allow_pickle=False
    ).shape == (10, 7)


def test_horizon_is_valid_failure_and_never_success(monkeypatch, request_payload):
    environment, policy = install_runtime(monkeypatch, succeed_at=None)
    result = worker.run_request(request_payload)
    assert result["completed"] is True and result["success"] is False
    assert result["stop_reason"] == "horizon"
    assert result["action_count"] == 220
    assert result["inference_count"] == 44
    assert environment.closed and policy.closed


def test_settling_success_is_unscored_and_preserves_executed_steps(
    monkeypatch, request_payload
):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.base import AgentResponse
    from alphadiana.scorer.native_episode import NativeEpisodeScorer

    _, policy = install_runtime(monkeypatch)
    state = {"steps": 0, "closed": False}

    async def start(task):
        pass

    async def observe():
        return {}

    def step(action):
        state["steps"] += 1
        return SimpleNamespace(obs={"step": state["steps"]}, done=False)

    config = request_payload["episode"]
    episode = native.LiberoEpisode.__new__(native.LiberoEpisode)
    episode.episode = config
    episode.benchmark = SimpleNamespace(
        get_tasks=lambda: [
            {
                "task_id": config["task_index"],
                "suite": config["suite"],
                "task_obj": SimpleNamespace(name=config["task_name"]),
            }
        ],
        start_episode=start,
        get_observation=observe,
        step=step,
        _env=SimpleNamespace(
            check_success=lambda: state["steps"] == 2,
            close=lambda: state.update(closed=True),
        ),
    )
    monkeypatch.setattr(native, "create_episode", lambda config: episode)
    monkeypatch.setattr(native, "_published_instruction", lambda task: "fixture")

    def forbidden_inference(inputs):
        pytest.fail("A settling success reached policy inference")

    monkeypatch.setattr(policy, "infer", forbidden_inference)
    result = worker.run_request(request_payload)
    assert result["completed"] is False and result["success"] is None
    assert "settling step 2" in result["error"]
    assert result["settling_action_count"] == 2
    assert result["action_count"] == result["inference_count"] == 0
    assert state["closed"] and policy.closed
    events = [
        json.loads(line)
        for line in Path(result["evidence_files"]["trace"]).read_text().splitlines()
    ]
    assert [
        item["action_index"]
        for item in events
        if item["event"] == "settling_action_completed"
    ] == [1, 2]
    task = BenchmarkTask(
        request_payload["task_id"], "fixture", True, {"robotics": config}
    )
    with pytest.raises(ValueError, match="incomplete"):
        NativeEpisodeScorer().score(
            task, AgentResponse(answer=None, response_json=result)
        )


@pytest.mark.parametrize("actions", [np.zeros((5, 7)), np.full((10, 7), np.nan)])
def test_malformed_chunk_executes_no_action(monkeypatch, request_payload, actions):
    environment, policy = install_runtime(monkeypatch, actions=actions)
    result = worker.run_request(request_payload)
    assert result["completed"] is False and result["success"] is None
    assert result["stop_reason"] == "error"
    assert result["action_count"] == 0
    assert result["inference_count"] == 1
    assert environment.closed and policy.closed
    assert "prediction_0001" in result["evidence_files"]


def test_inference_exception_keeps_partial_evidence_and_closes(
    monkeypatch, request_payload
):
    environment, policy = install_runtime(monkeypatch, infer_error=True)
    result = worker.run_request(request_payload)
    assert result["completed"] is False
    assert result["success"] is None
    assert result["inference_count"] == 1
    assert "service disconnected" in result["error"]
    assert "input_0001" in result["evidence_files"]
    assert environment.closed and policy.closed


def test_cleanup_failure_invalidates_success_and_still_closes_policy(
    monkeypatch, request_payload
):
    environment, policy = install_runtime(monkeypatch, cleanup_error=True)
    result = worker.run_request(request_payload)
    assert result["completed"] is False and result["success"] is None
    assert "cleanup failed" in result["error"]
    assert environment.closed and policy.closed


def test_rejects_nonzero_rollout_before_acquisition(monkeypatch, request_payload):
    request_payload["episode"]["episode_index"] = 1
    monkeypatch.setattr(
        native, "create_policy", lambda config: pytest.fail("must not acquire")
    )
    result = worker.run_request(request_payload)
    assert result["completed"] is False
    assert "episode_index zero" in result["error"]


def test_robocasa_request_has_no_task_index(request_payload):
    request_payload["episode"] = {
        "benchmark": "robocasa",
        "suite": "atomic_seen",
        "category": "atomic_seen",
        "task_name": "CloseFridge",
        "horizon": 900,
        "seed": 7,
        "episode_index": 0,
        "split": "pretrain",
    }
    worker._validate_request(request_payload)


def test_reuses_identical_agent_request(monkeypatch, request_payload):
    from pathlib import Path

    install_runtime(monkeypatch)
    record_dir = Path(request_payload["record_dir"])
    record_dir.mkdir()
    (record_dir / "request.json").write_text(json.dumps(request_payload))
    result = worker.run_request(request_payload)
    assert result["completed"] is True


def test_conflicting_existing_request_fails_before_runtime(
    monkeypatch, request_payload
):
    from pathlib import Path

    monkeypatch.setattr(
        native, "create_policy", lambda config: pytest.fail("must not acquire")
    )
    record_dir = Path(request_payload["record_dir"])
    record_dir.mkdir()
    (record_dir / "request.json").write_text('{"task_id": "different"}')
    result = worker.run_request(request_payload)
    assert result["completed"] is False
    assert "differs from the worker request" in result["error"]


def test_actual_agent_to_real_worker_reports_missing_dependency(
    tmp_path, request_payload
):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.direct_vla.agent import (
        DirectVLAAgent,
        DirectVLAExecutionError,
    )

    # Keep NumPy available, but make the absent optional client deterministic
    # even on a developer machine that happens to have OpenPI installed.
    modules = tmp_path / "optional-modules"
    modules.mkdir()
    (modules / "openpi_client.py").write_text(
        'raise ModuleNotFoundError("constructed fixture: OpenPI client missing")\n'
    )
    agent = DirectVLAAgent()
    agent.setup(
        {
            "python_executable": sys.executable,
            "policy": request_payload["policy"],
            "environment": {"PYTHONPATH": str(modules)},
            "episode_timeout_sec": 30,
        }
    )
    lifecycle = tmp_path / "run" / "lifecycle" / "execution.json"
    task = BenchmarkTask(
        request_payload["task_id"],
        "fixture",
        True,
        {
            "robotics": request_payload["episode"],
            "execution_id": "fixture123",
            "_lifecycle_path": str(lifecycle),
        },
    )
    with pytest.raises(DirectVLAExecutionError) as caught:
        agent.solve(task)
    result = caught.value.partial_response.response_json
    assert "OpenPI client missing" in result["error"]
    assert "FileExistsError" not in result["error"]
    assert result["completed"] is False and result["success"] is None


def test_standalone_worker_emits_error_result_without_host_imports(
    tmp_path, request_payload
):
    request_payload["episode"]["episode_index"] = 1
    request_path, output_path = tmp_path / "request.json", tmp_path / "output.json"
    request_path.write_text(json.dumps(request_payload))
    completed = subprocess.run(
        [
            sys.executable,
            "-S",
            worker.__file__,
            "--request",
            str(request_path),
            "--output",
            str(output_path),
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert completed.returncode == 1
    result = json.loads(output_path.read_text())
    assert result["schema_version"] == 1
    assert result["task_id"] == request_payload["task_id"]
    assert result["completed"] is False
    assert "episode_index zero" in result["error"]
