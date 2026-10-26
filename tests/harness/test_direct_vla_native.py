"""Constructed CPU adapter contracts; these do not establish simulator/model parity."""

import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from alphadiana.harness.direct_vla import native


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


@pytest.fixture
def image_tools_fixture(monkeypatch):
    module = ModuleType("openpi_client")
    module.image_tools = SimpleNamespace(
        resize_with_pad=lambda image, height, width: image[:height, :width],
        convert_to_uint8=lambda image: image,
    )
    monkeypatch.setitem(sys.modules, "openpi_client", module)


def test_libero_input_preserves_harness_image_orientation(image_tools_fixture):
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


def test_robocasa_state_order_and_three_cameras(image_tools_fixture):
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
            calls["resets"] += 1
            return {}, {}

        def step(self, action):
            # The Gym terminal flags are not the native task success oracle.
            return {}, 0.0, True, True, {"success": False}

        def close(self):
            calls["closed"] = True

    environment = Environment()
    calls["resets"] = 0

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
        calls["makes"] = calls.get("makes", 0) + 1
        return environment

    gym.make = make
    monkeypatch.setitem(sys.modules, "gymnasium", gym)
    benchmark = native._robocasa_benchmark_class()()
    benchmark.reset({"name": "CloseFridge", "episode_idx": 0})
    assert calls["make"]["seed"] == 7
    assert calls["reset"] == {}
    result = benchmark.step({"actions": np.zeros(12)})
    assert result.done is False and result.info["success"] is False
    with pytest.raises(ValueError, match="in order from episode 0"):
        benchmark.reset({"name": "CloseFridge", "episode_idx": 0})
    # Later episodes reset the same seeded environment, as the official evaluator does.
    benchmark.reset({"name": "CloseFridge", "episode_idx": 1})
    assert (calls["makes"], calls["resets"], calls["reset"]) == (1, 2, {})
    benchmark.cleanup()
    assert calls["closed"] is True


@pytest.mark.parametrize("value", ["false", 1, None, 0.0])
def test_native_oracle_rejects_nonboolean_values(value):
    with pytest.raises(ValueError, match="boolean"):
        native._native_success(value)


def test_executable_actions_check_whole_chunk_and_discretize_libero_gripper():
    chunk = np.zeros((10, 7))
    chunk[:3, -1] = [-0.2, 0.0, 0.7]
    actions = native.executable_actions(chunk, "liberopro", limit=3)
    assert [action[-1] for action in actions] == [-1.0, 0.0, 1.0]
    assert len(native.executable_actions(chunk, "liberopro", limit=520)) == 5
    robocasa = np.full((50, 12), 0.5)
    assert native.executable_actions(robocasa, "robocasa", limit=2)[1][-1] == 0.5
    chunk[9, 0] = np.nan  # Outside the executed prefix, still rejected.
    with pytest.raises(ValueError, match="finite"):
        native.executable_actions(chunk, "liberopro", limit=1)
    with pytest.raises(ValueError, match="shape"):
        native.executable_actions(np.zeros((5, 7)), "liberopro", limit=1)


def test_libero_state_uses_the_official_float64_axis_angle():
    quat = np.array([0.0, 0.70710678, 0.0, 0.70710678])
    episode = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
    episode.task = {}
    episode._raw_observation = {
        "robot0_eef_pos": np.array([0.1, -0.2, 0.3]),
        "robot0_eef_quat": quat.copy(),
        "robot0_gripper_qpos": np.array([0.04, -0.04]),
    }
    # The harness's own state rounds the axis-angle to float32.
    episode.benchmark = SimpleNamespace(
        make_obs=lambda raw, task: {"states": np.zeros(8, dtype=np.float32)}
    )
    state = episode.observe()["states"]
    expected_angle = 2.0 * np.arccos(0.70710678) / np.sqrt(1.0 - 0.70710678**2)
    assert state.dtype == np.float64
    assert state.tolist()[:3] == [0.1, -0.2, 0.3]
    assert state.tolist()[6:] == [0.04, -0.04]
    assert np.isclose(state[4], 0.70710678 * expected_angle, rtol=0, atol=1e-12)
    assert episode._raw_observation["robot0_eef_quat"].tolist() == quat.tolist()


def test_libero_preserves_apollo_neutral_gripper():
    submitted = []
    environment = SimpleNamespace(
        step=lambda action: (submitted.append(action) or {"fresh": True}, 0, False, {}),
        check_success=lambda: False,
    )
    episode = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
    episode.benchmark = SimpleNamespace(_env=environment)
    [action] = native.executable_actions(np.zeros((10, 7)), "liberopro", limit=1)
    assert episode.step(action) is False
    assert submitted == [[0.0] * 7]
    assert episode._raw_observation == {"fresh": True}


def test_libero_rejects_already_successful_initial_state(monkeypatch):
    async def start(task):
        return None

    benchmark = SimpleNamespace(
        get_tasks=lambda: [
            {
                "task_id": 0,
                "suite": "libero_10_task",
                "task_obj": SimpleNamespace(name="example"),
            }
        ],
        start_episode=start,
        _env=SimpleNamespace(check_success=lambda: True),
    )
    stream = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
    stream.benchmark = benchmark
    stream.stream = {"task_index": 0, "suite": "libero_10_task", "task_name": "example"}
    stream.task, stream._next_episode = None, 0
    monkeypatch.setattr(native, "_published_instruction", lambda task: "move")
    with pytest.raises(ValueError, match="already successful"):
        stream.start_episode(0, lambda phase, index, action: None)


@pytest.fixture
def libero_settling_episode(monkeypatch):
    def make_episode(*, success_steps=(), terminal_steps=()):
        calls = SimpleNamespace(steps=0, oracle_checks=[], recordings=[], episodes=[])

        async def start(task):
            calls.episodes.append(task["episode_idx"])

        def step(action):
            calls.steps += 1
            return {"step": calls.steps}, 0.0, calls.steps in terminal_steps, {}

        def check_success():
            calls.oracle_checks.append(calls.steps)
            return calls.steps in success_steps

        def record(phase, index, action):
            calls.recordings.append((phase, index, list(action)))

        episode = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
        episode.stream = {
            "task_index": 0,
            "suite": "libero_10_task",
            "task_name": "example",
        }
        episode.task, episode._next_episode, episode._raw_observation = None, 0, None
        episode.benchmark = SimpleNamespace(
            get_tasks=lambda: [
                {
                    "task_id": 0,
                    "suite": "libero_10_task",
                    "task_obj": SimpleNamespace(name="example"),
                }
            ],
            start_episode=start,
            _env=SimpleNamespace(step=step, check_success=check_success),
        )
        return episode, calls, record

    monkeypatch.setattr(native, "_published_instruction", lambda task: "move")
    return make_episode


@pytest.mark.parametrize(
    "success_steps,terminal_steps",
    [(tuple(range(2, 11)), ()), ((), (2,)), ((2,), ())],
    ids=["native-success", "terminal-without-success", "transient-native-success"],
)
def test_libero_stops_at_invalid_settling_step_and_keeps_evidence(
    libero_settling_episode, success_steps, terminal_steps
):
    episode, calls, record = libero_settling_episode(
        success_steps=success_steps, terminal_steps=terminal_steps
    )
    with pytest.raises(ValueError, match="settling step 2 must not terminate"):
        episode.start_episode(0, record)

    assert calls.steps == 2
    assert calls.oracle_checks == [0, 1, 2]
    assert episode._raw_observation == {"step": 2}
    assert calls.recordings == [
        (phase, index, [0.0] * 6 + [-1.0])
        for index in (1, 2)
        for phase in ("attempt", "completed")
    ]


def test_libero_normal_settling_executes_and_records_ten_steps(libero_settling_episode):
    episode, calls, record = libero_settling_episode()
    episode.start_episode(0, record)

    assert calls.steps == 10
    assert calls.oracle_checks == list(range(11))
    assert episode._raw_observation == {"step": 10}
    assert calls.recordings == [
        (phase, index, [0.0] * 6 + [-1.0])
        for index in range(1, 11)
        for phase in ("attempt", "completed")
    ]


def test_libero_episodes_reuse_the_environment_in_order(libero_settling_episode):
    episode, calls, record = libero_settling_episode()
    episode.start_episode(0, record)
    episode.start_episode(1, record)
    # vla_eval keeps one environment per task and loads initial state episode_idx.
    assert calls.episodes == [0, 1]
    assert calls.steps == 20
    with pytest.raises(ValueError, match="in order from episode 0"):
        episode.start_episode(3, record)
