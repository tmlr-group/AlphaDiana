"""Constructed CPU contracts; these do not establish simulator/model parity."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from alphadiana.harness.direct_vla import native, provenance, worker


@pytest.fixture
def request_payload(tmp_path):
    return {
        "stream": {
            "benchmark": "liberopro",
            "suite": "libero_spatial_lan",
            "task_name": "pick_up_the_bowl",
            "task_index": 0,
            "horizon": 220,
            "seed": 7,
            "episode_count": 1,
        },
        "policy": {
            "host": "localhost",
            "port": 8000,
            "checkpoint": "fixture-checkpoint",
            "runtime_version": "fixture-runtime",
        },
        "record_dir": str(tmp_path / "stream"),
    }


def install_runtime(
    monkeypatch,
    *,
    succeed_at=(2,),
    actions=None,
    cleanup_error=False,
    infer_error_episode=None,
    invalid_episode=None,
):
    """Constructed environment; ``succeed_at[k]`` is episode k's success step (None: never)."""

    class Environment:
        def __init__(self):
            self.episodes = []
            self.count = 0
            self.closed = False

        def asset_files(self):
            return {}

        def start_episode(self, index, record_settling):
            self.episodes.append(index)
            self.count = 0
            if index == invalid_episode:
                raise native.InvalidEpisode("constructed settling success")

        def observe(self):
            return {"fixture": True}

        def step(self, action):
            self.count += 1
            return self.count == succeed_at[self.episodes[-1]]

        def close(self):
            self.closed = True
            if cleanup_error:
                raise RuntimeError("renderer failed to close")

    class Policy:
        metadata = {"fixture": "constructed"}

        def __init__(self):
            self.closed = False

        def infer(self, inputs):
            if environment.episodes[-1] == infer_error_episode:
                raise RuntimeError("service disconnected")
            return {"actions": np.zeros((10, 7)) if actions is None else actions}

        def close(self):
            self.closed = True

    environment, policy = Environment(), Policy()
    streams = []

    def create_stream(stream):
        streams.append(stream)
        return environment

    monkeypatch.setattr(native, "create_stream", create_stream)
    monkeypatch.setattr(native, "OpenPIPolicy", lambda config: policy)
    # A constructed runtime has no packages to pin; provenance has its own tests.
    monkeypatch.setitem(provenance.REFERENCE, "liberopro", {})
    monkeypatch.setattr(
        native,
        "prepare_policy_inputs",
        lambda obs, benchmark: {
            "observation/state": np.zeros(8),
            "prompt": "fixture instruction",
        },
    )
    return environment, policy, streams


def read_trace(directory):
    return [
        json.loads(line)
        for line in (directory / "trace.jsonl").read_text().splitlines()
    ]


def test_success_stops_inside_chunk_and_retains_inputs_predictions_actions(
    monkeypatch, request_payload
):
    environment, policy, _ = install_runtime(monkeypatch)
    result = worker.run_request(request_payload)
    assert result["completed"] is True
    [episode] = result["episodes"]
    assert episode["success"] is True and episode["stop_reason"] == "native_success"
    assert (episode["action_count"], episode["inference_count"]) == (2, 1)
    assert environment.closed and policy.closed
    assert result["policy"]["checkpoint_verified"] is False
    record_dir = Path(request_payload["record_dir"])
    episode_dir = record_dir / "episode-000"
    attempts = [
        item for item in read_trace(episode_dir) if item["event"] == "action_attempt"
    ]
    assert [item["action_index"] for item in attempts] == [1, 2]
    assert attempts[0]["action"] == [0.0] * 7
    with np.load(episode_dir / "input-0001.npz", allow_pickle=False) as inputs:
        assert inputs["prompt"].item() == "fixture instruction"
    assert np.load(episode_dir / "prediction-0001.npy", allow_pickle=False).shape == (
        10,
        7,
    )
    assert (
        json.loads((record_dir / "server-metadata.json").read_text()) == policy.metadata
    )
    runtime = json.loads((record_dir / "runtime.json").read_text())
    assert runtime == {"packages": {}, "files": {}}


def test_unsupported_runtime_fails_the_stream_before_any_episode(
    monkeypatch, request_payload
):
    environment, _, _ = install_runtime(monkeypatch)
    absent = {"provenance_fixture_absent": {"version": "1"}}
    monkeypatch.setitem(provenance.REFERENCE, "liberopro", absent)

    def forbidden_connection(config):
        pytest.fail("A refused runtime connected to the policy server")

    monkeypatch.setattr(native, "OpenPIPolicy", forbidden_connection)
    result = worker.run_request(request_payload)
    assert result["completed"] is False and result["episodes"] == []
    assert "unsupported simulator runtime" in result["error"]
    assert environment.episodes == [] and environment.closed
    record_dir = Path(request_payload["record_dir"])
    runtime = json.loads((record_dir / "runtime.json").read_text())
    package = runtime["packages"]["provenance_fixture_absent"]
    assert "ModuleNotFoundError" in package["error"]


def test_horizon_is_valid_failure_and_never_success(monkeypatch, request_payload):
    environment, policy, _ = install_runtime(monkeypatch, succeed_at=(None,))
    result = worker.run_request(request_payload)
    [episode] = result["episodes"]
    assert result["completed"] is True
    assert episode["completed"] is True and episode["success"] is False
    assert episode["stop_reason"] == "horizon"
    assert (episode["action_count"], episode["inference_count"]) == (220, 44)
    assert environment.closed and policy.closed


def test_stream_runs_episodes_in_order_on_one_environment(monkeypatch, request_payload):
    request_payload["stream"]["episode_count"] = 3
    environment, policy, streams = install_runtime(monkeypatch, succeed_at=(2, None, 4))
    result = worker.run_request(request_payload)
    assert result["completed"] is True
    assert len(streams) == 1 and environment.episodes == [0, 1, 2]
    assert [episode["episode_index"] for episode in result["episodes"]] == [0, 1, 2]
    assert [episode["success"] for episode in result["episodes"]] == [True, False, True]
    record_dir = Path(request_payload["record_dir"])
    assert sorted(path.name for path in record_dir.glob("episode-*")) == [
        "episode-000",
        "episode-001",
        "episode-002",
    ]
    assert environment.closed and policy.closed


def test_stream_stops_at_the_first_runtime_failure(monkeypatch, request_payload):
    request_payload["stream"]["episode_count"] = 3
    environment, policy, _ = install_runtime(
        monkeypatch, succeed_at=(2, 2, 2), infer_error_episode=1
    )
    result = worker.run_request(request_payload)
    assert result["completed"] is False
    assert "episode 1" in result["error"] and "service disconnected" in result["error"]
    assert [episode["completed"] for episode in result["episodes"]] == [True, False]
    assert environment.episodes == [0, 1]
    assert not (Path(request_payload["record_dir"]) / "episode-002").exists()
    events = [
        item["event"]
        for item in read_trace(Path(request_payload["record_dir"]) / "episode-001")
    ]
    assert events[-2:] == ["episode_error", "episode_finished"]
    assert environment.closed and policy.closed


def test_invalid_episode_stays_unscored_and_the_stream_continues(
    monkeypatch, request_payload
):
    request_payload["stream"]["episode_count"] = 3
    environment, policy, _ = install_runtime(
        monkeypatch, succeed_at=(2, 2, 2), invalid_episode=1
    )
    result = worker.run_request(request_payload)
    assert result["completed"] is True and "error" not in result
    assert [episode["stop_reason"] for episode in result["episodes"]] == [
        "native_success",
        "invalid",
        "native_success",
    ]
    assert result["episodes"][1]["success"] is None
    assert environment.episodes == [0, 1, 2]
    events = [
        item["event"]
        for item in read_trace(Path(request_payload["record_dir"]) / "episode-001")
    ]
    assert events[-2:] == ["episode_invalid", "episode_finished"]
    assert environment.closed and policy.closed


def test_successful_worker_episode_is_accepted_by_the_scorer(
    monkeypatch, request_payload
):
    from alphadiana.benchmarks.robotics.benchmark import LiberoProBenchmark
    from alphadiana.harness.base import AgentResponse
    from alphadiana.scorer.native_episode import NativeEpisodeScorer

    [task] = LiberoProBenchmark().load_tasks(
        {"suites": ["libero_spatial_lan"], "task_indices": [0]}
    )
    episode = task.metadata["robotics"]
    # The constructed runtime loads no task files, so its stream pins none.
    request_payload["stream"] = {
        key: value
        for key, value in episode.items()
        if key not in ("episode_index", "asset_sha256")
    }
    install_runtime(monkeypatch)
    [result] = worker.run_request(request_payload)["episodes"]
    judgment = NativeEpisodeScorer().score(
        task, AgentResponse(answer=result["success"], response_json=result)
    )
    assert (judgment.correct, judgment.score) == (True, 1.0)


def test_settling_success_is_unscored_and_preserves_executed_steps(
    monkeypatch, request_payload
):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.base import AgentResponse
    from alphadiana.scorer.native_episode import NativeEpisodeScorer

    _, policy, _ = install_runtime(monkeypatch)
    state = {"steps": 0, "closed": False}

    async def start(task):
        pass

    def step(action):
        state["steps"] += 1
        return {"step": state["steps"]}, 0.0, False, {}

    config = request_payload["stream"]
    stream = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
    stream.stream, stream.task = config, None
    stream.asset_files = lambda: {}  # No LIBERO installation to locate files in.
    stream.benchmark = SimpleNamespace(
        get_tasks=lambda: [
            {
                "task_id": config["task_index"],
                "suite": config["suite"],
                "task_obj": SimpleNamespace(name=config["task_name"]),
            }
        ],
        start_episode=start,
        _env=SimpleNamespace(
            env=SimpleNamespace(horizon=1000),
            step=step,
            check_success=lambda: state["steps"] == 2,
            close=lambda: state.update(closed=True),
        ),
    )
    monkeypatch.setattr(native, "create_stream", lambda config: stream)
    monkeypatch.setattr(native, "_published_instruction", lambda task: "fixture")

    def forbidden_inference(inputs):
        pytest.fail("A settling success reached policy inference")

    monkeypatch.setattr(policy, "infer", forbidden_inference)
    result = worker.run_request(request_payload)
    [episode] = result["episodes"]
    # The episode is invalid, not a runtime failure: the stream still completes.
    assert result["completed"] is True
    assert episode["completed"] is False and episode["success"] is None
    assert episode["stop_reason"] == "invalid"
    assert "settling step 2" in episode["error"]
    assert episode["settling_action_count"] == 2
    assert episode["action_count"] == episode["inference_count"] == 0
    assert state["closed"] and policy.closed
    trace = read_trace(Path(request_payload["record_dir"]) / "episode-000")
    completed = [
        item["action_index"]
        for item in trace
        if item["event"] == "settling_action_completed"
    ]
    assert completed == [1, 2]
    task = BenchmarkTask(
        "fixture-task", "fixture", True, {"robotics": {**config, "episode_index": 0}}
    )
    with pytest.raises(ValueError, match="incomplete"):
        NativeEpisodeScorer().score(
            task, AgentResponse(answer=None, response_json=episode)
        )


@pytest.mark.parametrize("actions", [np.zeros((5, 7)), np.full((10, 7), np.nan)])
def test_malformed_chunk_executes_no_action(monkeypatch, request_payload, actions):
    environment, policy, _ = install_runtime(monkeypatch, actions=actions)
    result = worker.run_request(request_payload)
    [episode] = result["episodes"]
    assert result["completed"] is False
    assert episode["stop_reason"] == "error" and episode["success"] is None
    assert (episode["action_count"], episode["inference_count"]) == (0, 1)
    assert environment.closed and policy.closed
    episode_dir = Path(request_payload["record_dir"]) / "episode-000"
    assert (episode_dir / "prediction-0001.npy").is_file()


def test_cleanup_failure_leaves_the_stream_incomplete(monkeypatch, request_payload):
    environment, policy, _ = install_runtime(monkeypatch, cleanup_error=True)
    result = worker.run_request(request_payload)
    assert result["completed"] is False
    assert "environment cleanup failed" in result["error"]
    assert environment.closed and policy.closed


def test_actual_agent_to_real_worker_reports_missing_dependency(
    tmp_path, request_payload
):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.direct_vla.agent import (
        DirectVLAAgent,
        DirectVLAExecutionError,
    )

    # Keep NumPy available, but make the absent simulator harness deterministic
    # even on a developer machine that happens to have vla_eval installed.
    modules = tmp_path / "optional-modules"
    (modules / "vla_eval").mkdir(parents=True)
    (modules / "vla_eval" / "__init__.py").write_text(
        'raise ModuleNotFoundError("constructed fixture: vla_eval missing")\n'
    )
    agent = DirectVLAAgent()
    agent.setup(
        {
            "python_executable": sys.executable,
            "policy": request_payload["policy"],
            "environment": {"PYTHONPATH": str(modules)},
            "timeout": 30,
        }
    )
    lifecycle = tmp_path / "run" / "lifecycle" / "execution.json"
    task = BenchmarkTask(
        "fixture-task",
        "fixture",
        True,
        {
            "robotics": {**request_payload["stream"], "episode_index": 0},
            "execution_id": "fixture123",
            "_lifecycle_path": str(lifecycle),
        },
    )
    with pytest.raises(DirectVLAExecutionError) as caught:
        agent.solve(task)
    result = caught.value.partial_response.response_json
    assert "vla_eval missing" in result["host_error"]
    assert result["completed"] is False and result["success"] is None


def test_standalone_worker_runs_without_diana_and_reports_bad_requests(
    tmp_path, request_payload
):
    # Simulator interpreters have no Diana: importing it must fail the script.
    blocked = tmp_path / "blocked"
    (blocked / "alphadiana").mkdir(parents=True)
    (blocked / "alphadiana" / "__init__.py").write_text(
        'raise ImportError("Diana is not installed in simulator runtimes")\n'
    )
    del request_payload["policy"]
    request_path, output_path = tmp_path / "request.json", tmp_path / "output.json"
    request_path.write_text(json.dumps(request_payload))
    command = [
        sys.executable,
        worker.__file__,
        "--request",
        str(request_path),
        "--output",
        str(output_path),
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={"PYTHONPATH": str(blocked)},
    )
    assert completed.returncode == 1, completed.stderr
    result = json.loads(output_path.read_text())
    assert result["schema_version"] == worker.RESULT_SCHEMA_VERSION
    assert result["task_name"] == request_payload["stream"]["task_name"]
    assert result["completed"] is False and result["episodes"] == []
    assert "KeyError" in result["error"]


def test_worker_retains_explicit_protocol_identity(monkeypatch, request_payload):
    install_runtime(monkeypatch)
    request_payload["stream"].update(initial_state_start=2, extra_episode_steps=1000)
    result = worker.run_request(request_payload)
    assert result["completed"]
    assert result["episodes"][0]["initial_state_start"] == 2
    assert result["episodes"][0]["extra_episode_steps"] == 1000
