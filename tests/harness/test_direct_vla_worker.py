"""Constructed CPU contracts; these do not establish simulator/model parity."""

import json
import subprocess
import sys
from types import ModuleType, SimpleNamespace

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
        "suite": "target50",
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


def test_metadata_subset_is_type_exact():
    native.require_metadata_subset(
        {"model": {"name": "pi05", "extra": 1}}, {"model": {"name": "pi05"}}
    )
    with pytest.raises(ValueError, match="metadata.model.flag"):
        native.require_metadata_subset(
            {"model": {"flag": 1}}, {"model": {"flag": True}}
        )
    with pytest.raises(ValueError, match="missing"):
        native.require_metadata_subset({}, {"model": "pi05"})


def image_tools_fixture(monkeypatch):
    module = ModuleType("openpi_client")
    module.image_tools = SimpleNamespace(
        resize_with_pad=lambda image, height, width: image[:height, :width],
        convert_to_uint8=lambda image: image,
    )
    monkeypatch.setitem(sys.modules, "openpi_client", module)


def test_libero_input_preserves_harness_image_orientation(monkeypatch):
    image_tools_fixture(monkeypatch)
    image = np.zeros((256, 256, 3), dtype=np.uint8)
    image[0, 0] = [1, 2, 3]
    observation = {
        "images": {"agentview": image, "wrist": image},
        "states": np.arange(8),
        "task_description": "move bowl",
    }
    inputs = native.prepare_policy_inputs(observation, "liberopro")
    assert inputs["observation/image"][0, 0].tolist() == [1, 2, 3]
    assert inputs["observation/state"].tolist() == list(range(8))
    observation["states"] = np.full(8, np.inf)
    with pytest.raises(ValueError, match="finite"):
        native.prepare_policy_inputs(observation, "liberopro")


def test_robocasa_state_order_and_three_cameras(monkeypatch):
    image_tools_fixture(monkeypatch)
    image = np.zeros((256, 256, 3), dtype=np.uint8)
    observation = {
        "images": {
            "video.robot0_agentview_left": image + 1,
            "video.robot0_eye_in_hand": image + 2,
            "video.robot0_agentview_right": image + 3,
        },
        "state": {
            "state.end_effector_position_relative": np.ones(3),
            "state.end_effector_rotation_relative": np.full(4, 2),
            "state.base_position": np.full(3, 3),
            "state.base_rotation": np.full(4, 4),
            "state.gripper_qpos": np.full(2, 5),
        },
        "task_description": "live instruction",
    }
    inputs = native.prepare_policy_inputs(observation, "robocasa")
    assert (
        inputs["observation/state"].tolist()
        == [1] * 3 + [2] * 4 + [3] * 3 + [4] * 4 + [5] * 2
    )
    assert inputs["observation/image"][0, 0, 0] == 1
    assert inputs["observation/wrist_image"][0, 0, 0] == 2
    assert inputs["observation/right_image"][0, 0, 0] == 3


def test_pro_instruction_comes_from_bddl_not_registry(monkeypatch, tmp_path):
    package = ModuleType("libero")
    module = ModuleType("libero.libero")
    module.get_libero_path = lambda name: str(tmp_path)
    package.libero = module
    monkeypatch.setitem(sys.modules, "libero", package)
    monkeypatch.setitem(sys.modules, "libero.libero", module)
    (tmp_path / "task.bddl").write_text(
        '(define (problem name) (:language "Move  The BOWL"))'
    )
    task = SimpleNamespace(problem_folder="", bddl_file="task.bddl")
    assert native._published_instruction(task) == "move the bowl"


def test_robocasa_adapter_seeds_construction_and_uses_native_success(monkeypatch):
    calls = {}

    class Environment:
        def reset(self, **kwargs):
            calls["reset"] = kwargs
            return {}, {}

        def step(self, action):
            # The Gym terminal flags are not the native task success oracle.
            return {}, 0.0, True, True, {"success": False}

        def close(self):
            calls["closed"] = True

    environment = Environment()

    class Harness:
        def __init__(self, **kwargs):
            self._split, self._seed, self._camera_size = "pretrain", 7, 256
            self._env = None
            self._recorder = SimpleNamespace(
                record_video=lambda frame: None, record_step=lambda **fields: None
            )

        def _extract_frame(self, observation):
            return None

    base = ModuleType("vla_eval.benchmarks.base")
    base.StepResult = SimpleNamespace
    benchmark_module = ModuleType("vla_eval.benchmarks.robocasa365.benchmark")
    benchmark_module.RoboCasa365Benchmark = Harness
    benchmark_module.decode_action = lambda action: action
    monkeypatch.setitem(sys.modules, base.__name__, base)
    monkeypatch.setitem(sys.modules, benchmark_module.__name__, benchmark_module)
    for name in ("robocasa", "robocasa.wrappers", "robocasa.wrappers.gym_wrapper"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    gym = ModuleType("gymnasium")

    def make(name, **kwargs):
        calls["make"] = {"name": name, **kwargs}
        return environment

    gym.make = make
    monkeypatch.setitem(sys.modules, "gymnasium", gym)
    benchmark = native._robocasa_benchmark_class()()
    benchmark.reset({"name": "CloseFridge", "episode_idx": 0})
    assert calls["make"]["seed"] == 7
    assert calls["reset"] == {}
    result = benchmark.step({"actions": np.zeros(12)})
    assert result.done is False and result.info["success"] is False
    with pytest.raises(ValueError, match="fresh rollout zero"):
        benchmark.reset({"name": "CloseFridge", "episode_idx": 0})
    benchmark.cleanup()
    assert calls["closed"] is True


@pytest.mark.parametrize("value", ["false", 1, None, 0.0])
def test_native_oracle_rejects_nonboolean_values(value):
    with pytest.raises(ValueError, match="boolean"):
        native._native_success(value)


def test_libero_preserves_apollo_neutral_gripper():
    from types import SimpleNamespace

    submitted = []
    environment = SimpleNamespace(
        step=lambda action: (submitted.append(action) or {"fresh": True}, 0, False, {}),
        check_success=lambda: False,
    )
    episode = native.LiberoEpisode.__new__(native.LiberoEpisode)
    episode.benchmark = SimpleNamespace(_env=environment)
    action = native.execution_action(np.zeros(7), "liberopro")
    assert action[-1] == 0
    assert episode.step(action) is False
    assert submitted == [[0.0] * 7]
    assert episode._raw == {"fresh": True}


def test_libero_rejects_already_successful_initial_state(monkeypatch):
    from types import SimpleNamespace

    async def start(task):
        return None

    async def observe():
        return {}

    benchmark = SimpleNamespace(
        get_tasks=lambda: [
            {
                "task_id": 0,
                "suite": "libero_10_task",
                "task_obj": SimpleNamespace(name="example"),
            }
        ],
        start_episode=start,
        get_observation=observe,
        _env=SimpleNamespace(check_success=lambda: True),
    )
    episode = native.LiberoEpisode.__new__(native.LiberoEpisode)
    episode.benchmark = benchmark
    episode.episode = {
        "task_index": 0,
        "suite": "libero_10_task",
        "task_name": "example",
    }
    monkeypatch.setattr(native, "_published_instruction", lambda task: "move")
    with pytest.raises(ValueError, match="already successful"):
        episode.start()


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
