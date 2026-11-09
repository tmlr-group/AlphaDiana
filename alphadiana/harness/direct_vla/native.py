"""Simulator and OpenPI adapters for one Direct VLA task stream.

The RoboCasa reset/termination adaptation follows AlphaApollo's Apache-2.0
``alphaapollo/common/execution/robotics/backends/robocasa/protocol.py``.
The underlying benchmark implementations are the Apache-2.0 AllenAI
vla-evaluation-harness ``libero/benchmark.py`` and ``robocasa365/benchmark.py``.
Simulator and OpenPI packages are imported where they are used: each simulator
interpreter has only its own benchmark stack installed.
"""

from __future__ import annotations

import asyncio
import math
import os
import re
import socket
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

# Each inference returns a fixed-shape chunk; the worker executes at most
# REPLAN_STEPS actions from it before observing again (the reference profiles).
ACTION_CHUNK_SHAPES = {"liberopro": (10, 7), "robocasa": (50, 12)}
REPLAN_STEPS = 5
_SOURCE_IMAGE_SIZE = 256
_POLICY_IMAGE_SIZE = 224
_POLICY_IMAGE_KEYS = (
    "observation/image",
    "observation/wrist_image",
    "observation/right_image",
)
_LIBERO_CAMERAS = ("agentview", "wrist")
_ROBOCASA_CAMERAS = (
    "video.robot0_agentview_left",
    "video.robot0_eye_in_hand",
    "video.robot0_agentview_right",
)
_ROBOCASA_STATE_FIELDS = (
    ("state.end_effector_position_relative", 3),
    ("state.end_effector_rotation_relative", 4),
    ("state.base_position", 3),
    ("state.base_rotation", 4),
    ("state.gripper_qpos", 2),
)
_LIBERO_SETTLING_STEPS = 10
_LIBERO_SETTLING_ACTION = [0.0] * 6 + [-1.0]
# The operator starts the policy server before the run; a server that does not
# accept a connection within this many seconds fails the stream.
POLICY_CONNECT_TIMEOUT = 60.0

# Receives the phase ("attempt" or "completed"), 1-based step index, and action.
SettlingRecorder = Callable[[str, int, list[float]], None]


class InvalidEpisode(ValueError):
    """The episode cannot be measured, but its environment can run the next one."""


def _numeric_array(value: Any, shape: tuple[int, ...], label: str) -> np.ndarray:
    array = np.asarray(value)
    if array.shape != shape or array.dtype.kind not in "uif":
        raise ValueError(f"{label} must be a numeric array with shape {shape}")
    if not np.isfinite(array).all():
        raise ValueError(f"{label} must contain only finite values")
    return np.ascontiguousarray(array)


def executable_actions(chunk: Any, benchmark: str, limit: int) -> list[np.ndarray]:
    """Validate a whole predicted chunk before returning the actions to execute.

    LIBERO grippers become -1 or +1, but a neutral 0 stays 0 as in Apollo;
    upstream vla-eval would turn it into +1.
    """
    actions = _numeric_array(chunk, ACTION_CHUNK_SHAPES[benchmark], "policy actions")
    selected = actions[: min(REPLAN_STEPS, limit)].copy()
    if benchmark == "liberopro":
        selected[:, -1] = np.sign(selected[:, -1])
    return list(selected)


def prepare_policy_inputs(
    observation: dict[str, Any], benchmark: str
) -> dict[str, Any]:
    """Project a benchmark observation onto the OpenPI input profile."""
    from openpi_client import image_tools

    prompt = observation.get("task_description")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("the runtime must provide a nonempty episode instruction")
    if benchmark == "liberopro":
        cameras = _LIBERO_CAMERAS
        state = _numeric_array(observation["states"], (8,), "LIBERO state")
    else:
        cameras = _ROBOCASA_CAMERAS
        state = np.concatenate(
            [
                _numeric_array(observation["state"][key], (width,), key)
                for key, width in _ROBOCASA_STATE_FIELDS
            ]
        )
        # Apollo's RoboCasa projection converts public proprioception to
        # float64 before inference. Preserve that wire dtype even when the
        # native Gym sensors return float32; normalization can depend on it.
        state = np.ascontiguousarray(state, dtype=np.float64)
    inputs = {"observation/state": state, "prompt": prompt}
    for input_key, camera in zip(_POLICY_IMAGE_KEYS, cameras):
        image = _numeric_array(
            observation["images"][camera],
            (_SOURCE_IMAGE_SIZE, _SOURCE_IMAGE_SIZE, 3),
            camera,
        )
        if image.dtype != np.uint8:
            raise ValueError(f"{camera} must contain uint8 RGB pixels")
        # Both harnesses already return upright images: LIBERO's make_obs
        # rotates them by 180 degrees and RoboCasa's Gym wrapper needs none.
        resized = image_tools.resize_with_pad(
            image, _POLICY_IMAGE_SIZE, _POLICY_IMAGE_SIZE
        )
        inputs[input_key] = np.ascontiguousarray(image_tools.convert_to_uint8(resized))
    return inputs


def require_metadata_subset(actual: Any, expected: Any, path: str = "metadata") -> None:
    """Compare only the explicitly requested fields, with exact value types."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            raise ValueError(f"{path} must be an object")
        for key, value in expected.items():
            if key not in actual:
                raise ValueError(f"{path}.{key} is missing from policy server metadata")
            require_metadata_subset(actual[key], value, f"{path}.{key}")
    elif type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{path} does not match the configured policy server metadata")


def wait_for_policy_server(host: str, port: int, timeout: float) -> None:
    """Return once the server accepts a TCP connection, or raise ConnectionError."""
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        try:
            socket.create_connection((host, port), timeout=max(remaining, 0.1)).close()
            return
        except OSError as exc:
            if remaining <= 0:
                raise ConnectionError(
                    f"policy server {host}:{port} accepted no connection "
                    f"within {timeout:g} s: {exc}"
                ) from exc
            time.sleep(min(1.0, remaining))


class OpenPIPolicy:
    """One connection to an operator-owned OpenPI server."""

    def __init__(self, config: dict[str, Any]) -> None:
        from alphacore.generation.vla.openpi_connection import OpenPIConnection

        if "infer_timeout_s" in config:
            from alphacore.generation.vla.openpi import BoundedOpenPIClient

            def checked_metadata(actual, expected):
                require_metadata_subset(actual, expected)
                return dict(actual)

            self._client = BoundedOpenPIClient(
                host=config["host"],
                port=config["port"],
                expected=config.get("expected_server_metadata", {}),
                startup_timeout_s=POLICY_CONNECT_TIMEOUT,
                infer_timeout_s=config["infer_timeout_s"],
                validate_expected=dict,
                validate_metadata=checked_metadata,
                client_identity="alphadiana.direct_vla",
                client_factory=OpenPIConnection,
            )
            self.metadata = self._client.provenance["server_reported"]
            return
        # Fail an absent server before opening Core's bounded metadata handshake.
        # The stream deadline remains owned by the outer agent.
        wait_for_policy_server(config["host"], config["port"], POLICY_CONNECT_TIMEOUT)
        self._client = OpenPIConnection(
            host=config["host"],
            port=config["port"],
            startup_timeout_s=POLICY_CONNECT_TIMEOUT,
        )
        try:
            self.metadata = self._client.get_server_metadata()
            require_metadata_subset(
                self.metadata, config.get("expected_server_metadata", {})
            )
        except BaseException:
            self.close()
            raise

    def infer(self, inputs: dict[str, Any]) -> dict[str, Any]:
        return self._client.infer(inputs)

    def close(self) -> None:
        """Close the connection, never the server; errors propagate."""
        client, self._client = self._client, None
        if client is not None:
            client.close()


def _native_success(value: Any) -> bool:
    if not isinstance(value, (bool, np.bool_)):
        raise ValueError("the native task success oracle must return a boolean")
    return bool(value)


def _quat2axisangle(quat: Any) -> np.ndarray:
    """Official OpenPI LIBERO client conversion (from robosuite), kept in float64."""
    quat = np.array(quat, dtype=np.float64)
    quat[3] = np.clip(quat[3], -1.0, 1.0)
    denominator = np.sqrt(1.0 - quat[3] * quat[3])
    if math.isclose(denominator, 0.0):
        return np.zeros(3)
    return (quat[:3] * 2.0 * math.acos(quat[3])) / denominator


def _libero_task_files(task_object: Any) -> dict[str, Path]:
    """The BDDL and initial-state files the LIBERO runtime loads for a task."""
    from libero.libero import get_libero_path

    folder = task_object.problem_folder
    return {
        "bddl": Path(get_libero_path("bddl_files")) / folder / task_object.bddl_file,
        "init_states": Path(get_libero_path("init_states"))
        / folder
        / task_object.init_states_file,
    }


def _published_instruction(task_object: Any) -> str:
    """Read the instruction from the task's BDDL file.

    LIBERO-Pro's language perturbations rewrite the BDDL text but keep the
    file name, so the registry's file-name language would be wrong.
    """
    path = _libero_task_files(task_object)["bddl"]
    content = path.read_text(encoding="utf-8")
    match = re.search(r'\(:language\s+(?:"([^"]+)"|([^\)]+))\)', content, re.IGNORECASE)
    if match is None:
        raise ValueError(
            f"LIBERO-Pro BDDL has no published language instruction: {path}"
        )
    return " ".join((match.group(1) or match.group(2) or "").lower().split())


class LiberoTaskStream:
    """One LIBERO-Pro task stream: contiguous episodes on one seeded environment.

    As in the official OpenPI evaluator, the environment is created and seeded
    once; each episode resets it, loads its initial state, and settles.
    """

    def __init__(self, stream: dict[str, Any]) -> None:
        from vla_eval.benchmarks.libero.benchmark import LIBEROBenchmark

        self.stream = stream
        self.benchmark = LIBEROBenchmark(
            suite=stream["suite"],
            seed=stream["seed"],
            env_seed=stream["seed"],
            num_steps_wait=0,  # start_episode() runs and records the settling actions.
            send_wrist_image=True,
            send_state=True,
            max_steps=stream["horizon"],
            quat_no_antipodal=True,
        )
        self.task: dict[str, Any] | None = None
        self._raw_observation: Any = None

    def asset_files(self) -> dict[str, Path]:
        """The task's BDDL and initial-state files, digested for provenance."""
        if self.task is None:
            self.task = self._resolve_task()
        return _libero_task_files(self.task["task_obj"])

    def start_episode(self, index: int, record_settling: SettlingRecorder) -> None:
        """Reset to the explicitly selected initial state, then settle.

        A state that is already successful, or a settling step that terminates
        or succeeds, invalidates only this episode: the next one resets anyway.
        """
        task = self._resolve_task() if self.task is None else self.task
        self.task = {
            **task,
            "episode_idx": self.stream.get("initial_state_start", 0) + index,
        }
        asyncio.run(self.benchmark.start_episode(self.task))
        # vla_eval's max_steps bounds its evaluator, not Robosuite itself.
        # Keep the native environment alive for the separately counted settling
        # steps and the entire policy budget, as the independent launcher does.
        self.benchmark._env.env.horizon = (
            self.stream["horizon"] + _LIBERO_SETTLING_STEPS
        )
        self._policy_step = 0
        if self._success():
            raise InvalidEpisode("LIBERO-Pro initial state is already successful")
        for step in range(1, _LIBERO_SETTLING_STEPS + 1):
            record_settling("attempt", step, _LIBERO_SETTLING_ACTION)
            done = self._execute(_LIBERO_SETTLING_ACTION)
            record_settling("completed", step, _LIBERO_SETTLING_ACTION)
            success = self._success()
            # The executed step stays in the trace, but a terminal settling
            # transition must never become a policy success.
            if done or success:
                raise InvalidEpisode(
                    f"LIBERO-Pro settling step {step} must not terminate "
                    "or reach task success"
                )

    def observe(self) -> dict[str, Any]:
        observation = self.benchmark.make_obs(self._raw_observation, self.task)
        # vla_eval rounds the axis-angle to float32; the official OpenPI client
        # and Apollo send it in float64.
        raw = self._raw_observation
        observation["states"] = np.concatenate(
            (
                raw["robot0_eef_pos"],
                _quat2axisangle(raw["robot0_eef_quat"]),
                raw["robot0_gripper_qpos"],
            )
        )
        return observation

    def step(self, action: np.ndarray) -> bool:
        """Execute one policy action and return native task success."""
        done = self._execute(action)
        self._policy_step += 1
        # Ask the native success oracle, not upstream's done-based get_result().
        success = self._success()
        if done and not success and self._policy_step < self.stream["horizon"]:
            raise InvalidEpisode(
                "LIBERO-Pro native termination before the policy budget"
            )
        return success

    def close(self) -> None:
        environment, self.benchmark._env = self.benchmark._env, None
        if environment is not None:
            environment.close()  # Upstream cleanup() would hide close errors.

    def _resolve_task(self) -> dict[str, Any]:
        matches = [
            task
            for task in self.benchmark.get_tasks()
            if task["task_id"] == self.stream["task_index"]
        ]
        if len(matches) != 1:
            raise ValueError(
                "LIBERO-Pro task index is absent or ambiguous in the runtime"
            )
        task = matches[0]
        if (task["suite"], task["task_obj"].name) != (
            self.stream["suite"],
            self.stream["task_name"],
        ):
            raise ValueError(
                "LIBERO-Pro runtime task differs from the requested catalog entry"
            )
        return {**task, "name": _published_instruction(task["task_obj"])}

    def _execute(self, action: Any) -> bool:
        # Step the environment directly: the action is already converted, and
        # upstream step() would turn a neutral 0 gripper into +1.
        self._raw_observation, _, done, _ = self.benchmark._env.step(
            np.asarray(action).tolist()
        )
        return done

    def _success(self) -> bool:
        return _native_success(self.benchmark._env.check_success())


def _robocasa_benchmark_class() -> type:
    """Adapt the upstream benchmark to Apollo's task-scoped OpenPI protocol.

    Defined lazily so that importing this module never loads a simulator.
    Adapted from AlphaApollo, Copyright 2026 TMLR Group, Apache License 2.0.
    https://github.com/tmlr-group/AlphaApollo/blob/main/
    alphaapollo/common/execution/robotics/backends/robocasa/protocol.py
    """
    from vla_eval.benchmarks.base import StepResult
    from vla_eval.benchmarks.robocasa365.benchmark import (
        RoboCasa365Benchmark,
        decode_action,
    )

    class _OpenPIRoboCasaBenchmark(RoboCasa365Benchmark):
        def _make_env(self, task_name: str) -> Any:
            os.environ.setdefault("MUJOCO_GL", "egl")
            import gymnasium as gym
            import robocasa.wrappers.gym_wrapper  # noqa: F401

            return gym.make(
                f"robocasa/{task_name}",
                split=self._split,
                seed=self._seed,
                enable_render=True,
                camera_widths=self._camera_size,
                camera_heights=self._camera_size,
                disable_env_checker=True,
            )

        def reset(self, task: dict[str, Any]) -> dict[str, Any]:
            if self._env is None:
                self._env = self._make_env(task["name"])
            # Seeded once at construction, as in the official evaluator and
            # Apollo; each episode resets without reseeding.
            observation, _ = self._env.reset()
            self._recorder.record_video(self._extract_frame(observation))
            return observation

        def step(self, action: dict[str, Any]) -> Any:
            observation, _, _, _, info = self._env.step(decode_action(action))
            if "success" not in info:
                raise ValueError("RoboCasa native step omitted its success result")
            success = _native_success(info["success"])
            self._recorder.record_video(self._extract_frame(observation))
            self._recorder.record_step(
                reward=float(success), done=success, success=success
            )
            return StepResult(
                obs=observation, reward=float(success), done=success, info=info
            )

        def cleanup(self) -> None:
            environment, self._env = self._env, None
            if environment is not None:
                environment.close()

    return _OpenPIRoboCasaBenchmark


class RoboCasaTaskStream:
    """One RoboCasa365 task stream: contiguous resets of one seeded environment."""

    def __init__(self, stream: dict[str, Any]) -> None:
        self.stream = stream
        self.benchmark = _robocasa_benchmark_class()(
            tasks=[stream["task_name"]],
            camera_size=_SOURCE_IMAGE_SIZE,
            split=stream["split"],
            seed=stream["seed"],
            success_check_interval=1,
        )
        self.task: dict[str, Any] | None = None
        self._raw_observation: Any = None

    def asset_files(self) -> dict[str, Path]:
        """None: tasks are code in the verified RoboCasa checkout.

        The separately downloaded kitchen assets are not digested.
        """
        return {}

    def start_episode(self, index: int, record_settling: SettlingRecorder) -> None:
        """Reset to the next scene of the stream; RoboCasa has no settling actions."""
        task = self._resolve_task() if self.task is None else self.task
        self.task = {**task, "episode_idx": index}
        asyncio.run(self.benchmark.start_episode(self.task))
        self._raw_observation = self.benchmark._last_result.obs

    def observe(self) -> dict[str, Any]:
        """Return the policy observation with its live sampled instruction."""
        observation = self.benchmark.make_obs(self._raw_observation, self.task)
        # Upstream make_obs falls back to the task name; model comparison needs
        # the instruction sampled at reset, so require it.
        prompt = self._raw_observation.get("annotation.human.task_description")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("RoboCasa reset supplied no live task instruction")
        return {**observation, "task_description": prompt}

    def step(self, action: np.ndarray) -> bool:
        """Execute one policy action and return native task success."""
        result = self.benchmark.step({"actions": action})
        self._raw_observation = result.obs
        return _native_success(result.info["success"])

    def close(self) -> None:
        self.benchmark.cleanup()

    def _resolve_task(self) -> dict[str, Any]:
        from robocasa.utils.dataset_registry_utils import get_task_horizon

        tasks = self.benchmark.get_tasks()
        if len(tasks) != 1 or tasks[0]["name"] != self.stream["task_name"]:
            raise ValueError(
                "RoboCasa task is absent from the target50 runtime registry"
            )
        if tasks[0]["suite"] != self.stream["suite"]:
            raise ValueError("RoboCasa task group differs from the requested catalog")
        extra = self.stream.get("extra_episode_steps", 0)
        if type(extra) is not int or extra < 0:
            raise ValueError("RoboCasa extra_episode_steps must be nonnegative")
        if (
            int(get_task_horizon(self.stream["task_name"])) + extra
            != self.stream["horizon"]
        ):
            raise ValueError(
                "RoboCasa runtime horizon differs from the requested catalog"
            )
        return tasks[0]


def create_stream(stream: dict[str, Any]) -> LiberoTaskStream | RoboCasaTaskStream:
    """Seed this worker's global NumPy stream once and build the task-stream adapter."""
    adapters = {"liberopro": LiberoTaskStream, "robocasa": RoboCasaTaskStream}
    if stream["benchmark"] not in adapters:
        raise ValueError(f"no Direct VLA task stream for {stream['benchmark']!r}")
    np.random.seed(stream["seed"])
    return adapters[stream["benchmark"]](stream)
