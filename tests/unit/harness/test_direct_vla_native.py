"""Constructed CPU adapter contracts; these do not establish simulator/model parity."""

import socket
import sys
import time
from pathlib import Path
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


@pytest.mark.parametrize("state_dtype", [np.float32, np.float64])
def test_robocasa_state_order_and_three_cameras(image_tools_fixture, state_dtype):
    image = np.zeros((256, 256, 3), dtype=np.uint8)
    observation = {
        "images": {
            "video.robot0_agentview_left": image + 1,
            "video.robot0_eye_in_hand": image + 2,
            "video.robot0_agentview_right": image + 3,
        },
        "state": {
            "state.end_effector_position_relative": np.ones(3, dtype=state_dtype),
            "state.end_effector_rotation_relative": np.full(4, 2, dtype=state_dtype),
            "state.base_position": np.full(3, 3, dtype=state_dtype),
            "state.base_rotation": np.full(4, 4, dtype=state_dtype),
            "state.gripper_qpos": np.full(2, 5, dtype=state_dtype),
        },
        "task_description": "live instruction",
    }
    inputs = native.prepare_policy_inputs(observation, "robocasa")
    # Apollo's public RoboCasa adapter sends float64, including when native
    # sensors return float32. Matching values alone misses this wire contract.
    assert inputs["observation/state"].dtype == np.float64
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
    task = SimpleNamespace(
        problem_folder="", bddl_file="task.bddl", init_states_file="task.init"
    )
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
    episode.stream, episode._policy_step = {"horizon": 220}, 0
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
        _env=SimpleNamespace(
            env=SimpleNamespace(horizon=1000), check_success=lambda: True
        ),
    )
    stream = native.LiberoTaskStream.__new__(native.LiberoTaskStream)
    stream.benchmark = benchmark
    stream.stream = {
        "task_index": 0,
        "suite": "libero_10_task",
        "task_name": "example",
        "horizon": 520,
    }
    stream.task = None
    monkeypatch.setattr(native, "_published_instruction", lambda task: "move")
    with pytest.raises(native.InvalidEpisode, match="already successful"):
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
            "horizon": 1520,
        }
        episode.task, episode._raw_observation = None, None
        episode.benchmark = SimpleNamespace(
            get_tasks=lambda: [
                {
                    "task_id": 0,
                    "suite": "libero_10_task",
                    "task_obj": SimpleNamespace(name="example"),
                }
            ],
            start_episode=start,
            _env=SimpleNamespace(
                env=SimpleNamespace(horizon=1000),
                step=step,
                check_success=check_success,
            ),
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
    with pytest.raises(
        native.InvalidEpisode, match="settling step 2 must not terminate"
    ):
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


def test_libero_episodes_reuse_the_environment(libero_settling_episode):
    episode, calls, record = libero_settling_episode()
    episode.start_episode(0, record)
    episode.start_episode(1, record)
    # vla_eval keeps one environment per task and loads initial state episode_idx.
    assert calls.episodes == [0, 1]
    assert calls.steps == 20


@pytest.mark.parametrize("horizon", [1220, 1280, 1520])
def test_libero_native_horizon_allows_the_full_extended_policy_budget(
    libero_settling_episode, horizon
):
    episode, calls, record = libero_settling_episode()
    episode.stream["horizon"] = horizon
    environment = episode.benchmark._env

    def bounded_step(action):
        if calls.steps >= environment.env.horizon:
            raise ValueError("executing action in terminated episode")
        calls.steps += 1
        return {}, 0.0, calls.steps == environment.env.horizon, {}

    environment.step = bounded_step
    episode.start_episode(0, record)
    for _ in range(horizon):
        assert episode.step(np.zeros(7)) is False
    assert calls.steps == horizon + 10


def test_libero_rejects_native_termination_before_the_policy_budget(
    libero_settling_episode,
):
    episode, _, record = libero_settling_episode(terminal_steps=(12,))
    episode.start_episode(0, record)
    assert episode.step(np.zeros(7)) is False
    with pytest.raises(native.InvalidEpisode, match="termination before"):
        episode.step(np.zeros(7))


def test_policy_server_wait_fails_fast_without_a_listener():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        native.wait_for_policy_server("127.0.0.1", listener.getsockname()[1], 1.0)
        closed_port = listener.getsockname()[1]
    started = time.monotonic()
    with pytest.raises(ConnectionError, match=f"127.0.0.1:{closed_port}"):
        native.wait_for_policy_server("127.0.0.1", closed_port, 0.3)
    assert time.monotonic() - started < 5


def test_policy_checks_the_server_before_opening_the_client(monkeypatch):
    from alphacore.generation.vla import openpi_connection

    clients = []
    monkeypatch.setattr(
        openpi_connection, "OpenPIConnection", lambda **kwargs: clients.append(kwargs)
    )

    def unreachable(host, port, timeout):
        raise ConnectionError(f"policy server {host}:{port} accepted no connection")

    monkeypatch.setattr(native, "wait_for_policy_server", unreachable)
    with pytest.raises(ConnectionError, match="127.0.0.1:8000"):
        native.OpenPIPolicy({"host": "127.0.0.1", "port": 8000})
    # No policy socket is constructed after the reachability check fails.
    assert clients == []


def test_policy_uses_core_transport_and_closes_after_metadata_rejection(monkeypatch):
    from alphacore.generation.vla import openpi_connection

    calls = []

    class Client:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        def get_server_metadata(self):
            return {"seed": 0}

        def close(self):
            calls.append("closed")

    monkeypatch.setattr(openpi_connection, "OpenPIConnection", Client)
    monkeypatch.setattr(native, "wait_for_policy_server", lambda *args: None)
    with pytest.raises(ValueError, match="seed"):
        native.OpenPIPolicy(
            {"host": "127.0.0.1", "port": 8000, "expected_server_metadata": {"seed": 7}}
        )
    assert calls == [
        {
            "host": "127.0.0.1",
            "port": 8000,
            "startup_timeout_s": native.POLICY_CONNECT_TIMEOUT,
        },
        "closed",
    ]


@pytest.mark.parametrize("scenario", ["success", "metadata_rejection", "timeout"])
def test_explicit_inference_deadline_uses_core_cleanup_without_retry(
    monkeypatch, scenario
):
    import threading

    from alphacore.generation.vla import openpi_connection

    closed = threading.Event()
    calls = []

    class Client:
        endpoint = "ws://constructed-policy"

        def __init__(self, **kwargs):
            pass

        def get_server_metadata(self):
            return {"seed": 0 if scenario == "metadata_rejection" else 7}

        def infer(self, inputs):
            calls.append(dict(inputs))
            if scenario == "timeout":
                assert closed.wait(2), "timed-out connection was not closed"
            return {"actions": np.zeros((50, 12))}

        def close(self):
            closed.set()

    monkeypatch.setattr(openpi_connection, "OpenPIConnection", Client)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        config = {
            "host": "127.0.0.1",
            "port": listener.getsockname()[1],
            "infer_timeout_s": 0.05,
            "expected_server_metadata": {"seed": 7},
        }
        if scenario == "metadata_rejection":
            with pytest.raises(ValueError, match="seed"):
                native.OpenPIPolicy(config)
            assert closed.is_set() and calls == []
            return
        policy = native.OpenPIPolicy(config)
        try:
            assert policy.metadata == {"seed": 7}
            if scenario == "timeout":
                with pytest.raises(TimeoutError, match="OpenPI inference"):
                    policy.infer({"prompt": "open the cabinet"})
                assert closed.is_set()
                with pytest.raises(RuntimeError, match="closed"):
                    policy.infer({"prompt": "must not retry"})
            else:
                assert policy.infer({"prompt": "open the cabinet"})[
                    "actions"
                ].shape == (50, 12)
            assert calls == [{"prompt": "open the cabinet"}]
        finally:
            policy.close()
        assert closed.is_set()


@pytest.fixture
def libero_runtime(monkeypatch):
    """Constructed vla_eval LIBERO module that records the adapter's arguments."""
    created = []

    class LIBEROBenchmark:
        def __init__(self, **kwargs):
            created.append(kwargs)

    module = ModuleType("vla_eval.benchmarks.libero.benchmark")
    module.LIBEROBenchmark = LIBEROBenchmark
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return created


@pytest.fixture
def robocasa_runtime(monkeypatch):
    """Constructed vla_eval/RoboCasa modules for the RoboCasa stream adapter."""
    created = []

    class Harness:
        def __init__(self, **kwargs):
            created.append(kwargs)

        def get_tasks(self):
            return [{"name": "CloseFridge", "suite": "atomic_seen"}]

        def make_obs(self, raw, task):
            return {"images": {}, "state": {}}

    base = ModuleType("vla_eval.benchmarks.base")
    base.StepResult = SimpleNamespace
    benchmark_module = ModuleType("vla_eval.benchmarks.robocasa365.benchmark")
    benchmark_module.RoboCasa365Benchmark = Harness
    benchmark_module.decode_action = lambda action: action
    registry = ModuleType("robocasa.utils.dataset_registry_utils")
    registry.get_task_horizon = lambda name: 900
    for module in (base, benchmark_module, registry):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    return created


LIBERO_STREAM = {
    "benchmark": "liberopro",
    "suite": "libero_10_task",
    "task_index": 0,
    "task_name": "example",
    "horizon": 520,
    "seed": 8,
    "episode_count": 2,
}
ROBOCASA_STREAM = {
    "benchmark": "robocasa",
    "suite": "atomic_seen",
    "task_name": "CloseFridge",
    "horizon": 900,
    "seed": 8,
    "split": "target",
    "episode_count": 2,
}


def test_libero_stream_owns_settling_and_seeds_once(libero_runtime):
    stream = native.create_stream(LIBERO_STREAM)
    assert isinstance(stream, native.LiberoTaskStream)
    # Upstream would run 10 unrecorded settling steps by default.
    assert libero_runtime == [
        {
            "suite": "libero_10_task",
            "seed": 8,
            "env_seed": 8,
            "num_steps_wait": 0,
            "send_wrist_image": True,
            "send_state": True,
            "max_steps": 520,
            "quat_no_antipodal": True,
        }
    ]
    assert np.random.rand() == np.random.RandomState(8).rand()


def test_robocasa_stream_forwards_split_and_seed(robocasa_runtime):
    stream = native.create_stream(ROBOCASA_STREAM)
    assert isinstance(stream, native.RoboCasaTaskStream)
    assert robocasa_runtime == [
        {
            "tasks": ["CloseFridge"],
            "camera_size": 256,
            "split": "target",
            "seed": 8,
            "success_check_interval": 1,
        }
    ]


def test_libero_stream_reports_the_task_files_it_loads(libero_runtime, monkeypatch):
    package, module = ModuleType("libero"), ModuleType("libero.libero")
    module.get_libero_path = lambda name: f"/assets/{name}"
    package.libero = module
    monkeypatch.setitem(sys.modules, "libero", package)
    monkeypatch.setitem(sys.modules, "libero.libero", module)
    stream = native.create_stream(LIBERO_STREAM)
    stream.task = {
        "task_obj": SimpleNamespace(
            problem_folder="libero_10_task",
            bddl_file="example.bddl",
            init_states_file="example.pruned_init",
        )
    }
    assert stream.asset_files() == {
        "bddl": Path("/assets/bddl_files/libero_10_task/example.bddl"),
        "init_states": Path("/assets/init_states/libero_10_task/example.pruned_init"),
    }


def test_robocasa_stream_pins_no_task_files(robocasa_runtime):
    assert native.create_stream(ROBOCASA_STREAM).asset_files() == {}


def test_create_stream_rejects_an_unknown_benchmark():
    with pytest.raises(ValueError, match="no Direct VLA task stream"):
        native.create_stream({**LIBERO_STREAM, "benchmark": "aime"})


def test_libero_runtime_task_must_match_the_catalog_entry(libero_runtime):
    stream = native.create_stream(LIBERO_STREAM)
    stream.benchmark = SimpleNamespace(
        get_tasks=lambda: [
            {
                "task_id": 0,
                "suite": "libero_10_task",
                "task_obj": SimpleNamespace(name="renamed"),
            }
        ]
    )
    with pytest.raises(ValueError, match="differs from the requested catalog"):
        stream.start_episode(0, lambda phase, index, action: None)


@pytest.mark.parametrize(
    "change,match",
    [({"horizon": 450}, "horizon differs"), ({"suite": "composite_seen"}, "group")],
)
def test_robocasa_runtime_must_match_the_catalog(robocasa_runtime, change, match):
    stream = native.create_stream({**ROBOCASA_STREAM, **change})
    with pytest.raises(ValueError, match=match):
        stream.start_episode(0, lambda phase, index, action: None)


def test_robocasa_observation_requires_the_live_instruction(robocasa_runtime):
    stream = native.create_stream(ROBOCASA_STREAM)
    stream.task, stream._raw_observation = {"name": "CloseFridge"}, {}
    with pytest.raises(ValueError, match="no live task instruction"):
        stream.observe()


def test_libero_initial_state_offset_reaches_actual_reset(libero_settling_episode):
    episode, calls, record = libero_settling_episode()
    episode.stream["initial_state_start"] = 2
    episode.start_episode(0, record)
    episode.start_episode(1, record)
    assert calls.episodes == [2, 3]
    assert calls.steps == 20


def test_robocasa_extended_budget_still_checks_the_native_registry(robocasa_runtime):
    stream = native.create_stream(
        {**ROBOCASA_STREAM, "horizon": 1900, "extra_episode_steps": 1000}
    )
    assert stream._resolve_task()["name"] == "CloseFridge"
    stream.stream["horizon"] = 1899
    with pytest.raises(ValueError, match="horizon differs"):
        stream._resolve_task()
