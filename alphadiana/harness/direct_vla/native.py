"""Optional simulator and OpenPI boundaries for one fresh Direct VLA episode.

The RoboCasa reset/termination adaptation follows AlphaApollo's Apache-2.0
``alphaapollo/common/execution/robotics/backends/robocasa/protocol.py``.
The underlying benchmark implementations are the Apache-2.0 AllenAI
vla-evaluation-harness ``libero/benchmark.py`` and ``robocasa365/benchmark.py``.
Neither AlphaApollo nor Diana's host dependencies are imported by this module.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

_LIBERO_ACTION_CHUNK_SHAPE = (10, 7)
_ROBOCASA_ACTION_CHUNK_SHAPE = (50, 12)
_SOURCE_IMAGE_SIZE = 256
_POLICY_IMAGE_SIZE = 224


def _array(value: Any, shape: tuple[int, ...], label: str) -> np.ndarray:
    import numpy as np

    array = np.asarray(value)
    if array.shape != shape or array.dtype.kind not in "uif":
        raise ValueError(f"{label} must be a numeric array with shape {shape}")
    if not np.isfinite(array).all():
        raise ValueError(f"{label} must contain only finite values")
    return np.ascontiguousarray(array)


def validate_actions(value: Any, benchmark: str) -> np.ndarray:
    """Validate the complete native OpenPI chunk before executing any part."""
    shape = (
        _LIBERO_ACTION_CHUNK_SHAPE
        if benchmark == "liberopro"
        else _ROBOCASA_ACTION_CHUNK_SHAPE
    )
    return _array(value, shape, "policy actions")


def execution_action(value: Any, benchmark: str) -> np.ndarray:
    """Expose the benchmark's gripper conversion in the executed-action trace."""
    shape = (
        _LIBERO_ACTION_CHUNK_SHAPE
        if benchmark == "liberopro"
        else _ROBOCASA_ACTION_CHUNK_SHAPE
    )
    width = shape[1]
    action = _array(value, (width,), "benchmark action").copy()
    if benchmark == "liberopro" and action[-1] != 0:
        action[-1] = -1.0 if action[-1] < 0 else 1.0
    return action


def _native_success(value: Any) -> bool:
    import numpy as np

    if not isinstance(value, (bool, np.bool_)):
        raise ValueError("the native task success oracle must return a boolean")
    return bool(value)


def prepare_policy_inputs(
    observation: dict[str, Any], benchmark: str
) -> dict[str, Any]:
    """Convert the harness observation to the known OpenPI benchmark profile."""
    import numpy as np
    from openpi_client import image_tools

    prompt = observation.get("task_description")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("the runtime must provide a nonempty episode instruction")
    images = observation["images"]
    if benchmark == "liberopro":
        camera_keys = ("agentview", "wrist")
        state = _array(observation["states"], (8,), "LIBERO state")
    else:
        camera_keys = (
            "video.robot0_agentview_left",
            "video.robot0_eye_in_hand",
            "video.robot0_agentview_right",
        )
        state_fields = (
            ("state.end_effector_position_relative", 3),
            ("state.end_effector_rotation_relative", 4),
            ("state.base_position", 3),
            ("state.base_rotation", 4),
            ("state.gripper_qpos", 2),
        )
        state = np.concatenate(
            [
                _array(observation["state"][key], (width,), key)
                for key, width in state_fields
            ]
        )
    inputs = {"observation/state": state, "prompt": prompt}
    output_keys = (
        "observation/image",
        "observation/wrist_image",
        "observation/right_image",
    )
    for output_key, camera_key in zip(output_keys, camera_keys):
        image = _array(
            images[camera_key], (_SOURCE_IMAGE_SIZE, _SOURCE_IMAGE_SIZE, 3), camera_key
        )
        if image.dtype != np.uint8:
            raise ValueError(f"{camera_key} must contain uint8 RGB pixels")
        # LIBERO make_obs already rotates both images by 180 degrees.
        # RoboCasa's Gym wrapper likewise supplies upright images.
        inputs[output_key] = np.ascontiguousarray(
            image_tools.convert_to_uint8(
                image_tools.resize_with_pad(
                    image, _POLICY_IMAGE_SIZE, _POLICY_IMAGE_SIZE
                )
            )
        )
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


class OpenPIPolicy:
    """Own one OpenPI connection and validate its declared server metadata."""

    def __init__(self, config: dict[str, Any]) -> None:
        from openpi_client.websocket_client_policy import WebsocketClientPolicy

        self._client = None
        try:
            self._client = WebsocketClientPolicy(
                host=config["host"], port=config["port"]
            )
            self.metadata = self._client.get_server_metadata()
            if not isinstance(self.metadata, dict):
                raise ValueError("policy server metadata must be an object")
            json.dumps(self.metadata, allow_nan=False)
            require_metadata_subset(
                self.metadata, config.get("expected_server_metadata", {})
            )
        except BaseException:
            self.close()
            raise

    def infer(self, inputs: dict[str, Any]) -> dict[str, Any]:
        return self._client.infer(inputs)

    def close(self) -> None:
        """Close the connection once; propagate errors from the owned socket."""
        client, self._client = self._client, None
        if client is None:
            return
        close = getattr(client, "close", None)
        if callable(close):
            close()
            return
        # The reference OpenPI client has no public close method. Keep this
        # compatibility seam local, and do not silently leak its connection.
        socket = getattr(client, "_ws", None)
        if socket is None or not callable(getattr(socket, "close", None)):
            raise RuntimeError(
                "OpenPI client exposes no supported socket cleanup method"
            )
        socket.close()


def create_policy(config: dict[str, Any]) -> OpenPIPolicy:
    """Open the model connection inside the simulator runtime."""
    return OpenPIPolicy(config)


def _published_instruction(task_object: Any) -> str:
    from libero.libero import get_libero_path

    path = (
        Path(get_libero_path("bddl_files"))
        / task_object.problem_folder
        / task_object.bddl_file
    )
    content = path.read_text(encoding="utf-8")
    match = re.search(r'\(:language\s+(?:"([^"]+)"|([^\)]+))\)', content, re.IGNORECASE)
    if match is None:
        raise ValueError(
            f"LIBERO-Pro BDDL has no published language instruction: {path}"
        )
    return " ".join((match.group(1) or match.group(2) or "").lower().split())


class LiberoEpisode:
    """Adapt one LIBERO-Pro rollout, including explicit recorded settling."""

    def __init__(self, episode: dict[str, Any]) -> None:
        from vla_eval.benchmarks.libero.benchmark import LIBEROBenchmark

        self.episode = episode
        self.benchmark = LIBEROBenchmark(
            suite=episode["suite"],
            seed=episode["seed"],
            env_seed=episode["seed"],
            # Diana records the official ten settling actions explicitly.
            num_steps_wait=0,
            send_wrist_image=True,
            send_state=True,
            max_steps=episode["horizon"],
            quat_no_antipodal=True,
        )
        self._raw_observation = None
        self._initial_observation = None
        self.task = None

    def start(
        self,
        record_settling: Callable[[str, int, list[float]], None] | None = None,
    ) -> None:
        """Reset and settle; the callback receives phase, step index, and action."""
        matches = [
            task
            for task in self.benchmark.get_tasks()
            if task["task_id"] == self.episode["task_index"]
        ]
        if len(matches) != 1:
            raise ValueError(
                "LIBERO-Pro task index is absent or ambiguous in the runtime"
            )
        task = matches[0]
        if task["suite"] != self.episode["suite"]:
            raise ValueError(
                "LIBERO-Pro runtime suite differs from the requested suite"
            )
        if task["task_obj"].name != self.episode["task_name"]:
            raise ValueError(
                "LIBERO-Pro runtime task name differs from the requested catalog"
            )
        self.task = {
            **task,
            "name": _published_instruction(task["task_obj"]),
            "episode_idx": 0,
        }
        asyncio.run(self.benchmark.start_episode(self.task))
        self._initial_observation = asyncio.run(self.benchmark.get_observation())
        if _native_success(self.benchmark._env.check_success()):
            raise ValueError("LIBERO-Pro initial state is already successful")
        action = [0.0] * (_LIBERO_ACTION_CHUNK_SHAPE[1] - 1) + [-1.0]
        for index in range(1, 11):
            if record_settling is not None:
                record_settling("attempt", index, action)
            result = self.benchmark.step({"actions": action})
            self._raw_observation = result.obs
            if record_settling is not None:
                record_settling("completed", index, action)
            # Keep the executed step's evidence before rejecting a terminal
            # settling transition; it must never become a policy success.
            success = _native_success(self.benchmark._env.check_success())
            if result.done or success:
                raise ValueError(
                    f"LIBERO-Pro settling step {index} must not terminate "
                    "or reach task success"
                )

    def observe(self) -> dict[str, Any]:
        """Return the current policy observation after start() has completed."""
        if self._raw_observation is not None:
            return self.benchmark.make_obs(self._raw_observation, self.task)
        return self._initial_observation

    def step(self, action: np.ndarray) -> bool:
        """Execute one benchmark action and return native task success."""
        if action[-1] == 0:
            # Apollo preserves neutral gripper input; the upstream harness
            # otherwise converts zero to +1. Our worker records this step.
            self._raw_observation, _, _, _ = self.benchmark._env.step(action.tolist())
        else:
            result = self.benchmark.step({"actions": action})
            self._raw_observation = result.obs
        # LIBERO's native oracle is independent of simulator time-limit done.
        # Do not use upstream get_result(), which equates done with success.
        return _native_success(self.benchmark._env.check_success())

    def close(self) -> None:
        environment, self.benchmark._env = self.benchmark._env, None
        if environment is not None:
            # Upstream cleanup suppresses close errors. Diana must expose them.
            environment.close()


def _robocasa_benchmark_class() -> type:
    """Adapt the upstream benchmark to Apollo's task-scoped OpenPI protocol.

    Define the subclass lazily so importing this module never loads a simulator.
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
            if self._env is not None or task.get("episode_idx") != 0:
                raise ValueError("this worker supports one fresh rollout zero per task")
            self._env = self._make_env(task["name"])
            self._current_task = task["name"]
            # Seed at construction once, exactly as Apollo; no reset(seed=...).
            observation, _ = self._env.reset()
            self._steps = 0
            self._success = False
            self._recorder.record_video(self._extract_frame(observation))
            return observation

        def step(self, action: dict[str, Any]) -> Any:
            observation, _, _, _, info = self._env.step(decode_action(action))
            self._steps += 1
            if "success" not in info:
                raise ValueError("RoboCasa native step omitted its success result")
            self._success = _native_success(info["success"])
            self._recorder.record_video(self._extract_frame(observation))
            self._recorder.record_step(
                reward=float(self._success),
                done=self._success,
                success=self._success,
            )
            return StepResult(
                obs=observation,
                reward=float(self._success),
                done=self._success,
                info=info,
            )

        def cleanup(self) -> None:
            environment, self._env = self._env, None
            if environment is not None:
                environment.close()

    return _OpenPIRoboCasaBenchmark


class RoboCasaEpisode:
    """Adapt one RoboCasa365 rollout using the OpenPI task-reset protocol."""

    def __init__(self, episode: dict[str, Any]) -> None:
        self.episode = episode
        self.benchmark = _robocasa_benchmark_class()(
            tasks=[episode["task_name"]],
            camera_size=_SOURCE_IMAGE_SIZE,
            split=episode["split"],
            seed=episode["seed"],
            success_check_interval=1,
        )
        self.task = None
        self._raw_observation = None
        self._initial_observation = None

    def start(
        self,
        record_settling: Callable[[str, int, list[float]], None] | None = None,
    ) -> None:
        """Reset one task; RoboCasa has no settling actions to record."""
        from robocasa.utils.dataset_registry_utils import get_task_horizon

        tasks = self.benchmark.get_tasks()
        if len(tasks) != 1 or tasks[0]["name"] != self.episode["task_name"]:
            raise ValueError(
                "RoboCasa task is absent from the target50 runtime registry"
            )
        if tasks[0]["suite"] != self.episode.get("category", self.episode["suite"]):
            raise ValueError(
                "RoboCasa task category differs from the requested catalog"
            )
        if int(get_task_horizon(self.episode["task_name"])) != self.episode["horizon"]:
            raise ValueError(
                "RoboCasa runtime horizon differs from the requested catalog"
            )
        self.task = {**tasks[0], "episode_idx": 0}
        asyncio.run(self.benchmark.start_episode(self.task))
        self._initial_observation = asyncio.run(self.benchmark.get_observation())

    def observe(self) -> dict[str, Any]:
        """Return the current observation with its live sampled instruction."""
        if self._raw_observation is not None:
            observation = self.benchmark.make_obs(self._raw_observation, self.task)
        else:
            observation = self._initial_observation
        # Upstream make_obs has a task-name fallback. A live instruction is
        # required for model comparison, so reject that fallback explicitly.
        raw = (
            self._raw_observation
            if self._raw_observation is not None
            else self.benchmark._last_result.obs
        )
        prompt = raw.get("annotation.human.task_description")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("RoboCasa reset supplied no live task instruction")
        return {**observation, "task_description": prompt}

    def step(self, action: np.ndarray) -> bool:
        """Execute one benchmark action and return native task success."""
        result = self.benchmark.step({"actions": action})
        self._raw_observation = result.obs
        return _native_success(result.info["success"])

    def close(self) -> None:
        self.benchmark.cleanup()


def create_episode(episode: dict[str, Any]) -> LiberoEpisode | RoboCasaEpisode:
    """Seed this fresh worker and construct its benchmark-specific episode."""
    import numpy as np

    np.random.seed(episode["seed"])
    if episode["benchmark"] == "liberopro":
        return LiberoEpisode(episode)
    return RoboCasaEpisode(episode)
