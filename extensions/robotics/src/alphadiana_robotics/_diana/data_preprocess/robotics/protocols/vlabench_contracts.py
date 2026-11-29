# Copyright 2026 TMLR Group
# Licensed under the Apache License, Version 2.0.

"""VLABench task and action contracts, importable without simulator dependencies."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from alphacore.environments.robotics.protocol import RobotProtocolError
from alphacore.environments.robotics.schemas import (
    RobotAction,
    RobotActionComponent,
    RobotActionLayout,
    RobotTask,
)
from alphadiana.data_preprocess.robotics.sources import VERSIONS

REVISION = VERSIONS["vlabench"]
OPENPI_REVISION = VERSIONS["vlabench-openpi"]
ENVIRONMENT_VERSION = f"vlabench-{REVISION}+mujoco-3.2.2"
TRACK = "track_1_in_distribution"
PROTOCOL = "openpi"
ACTION_FORMAT = "vlabench_absolute_ee_7d"
ROBOT_FRAME_OFFSET = (0.0, -0.4, 0.78)
ACTION_LAYOUT = RobotActionLayout(
    layout_id="openpi_vlabench_absolute_ee_7d.v2",
    action_kind="continuous",
    controller_type="inverse_kinematics",
    control_mode="absolute_pose",
    components=(
        RobotActionComponent("position", 3, "absolute_xyz", "m", "vlabench_training_origin"),
        RobotActionComponent("rotation", 3, "euler_xyz", "rad", "world"),
        RobotActionComponent("gripper", 1, "open_if_ge_0.1", "command", "gripper"),
    ),
    robot_ids=("primary",),
    end_effector_ids=("primary",),
)


class VLABenchProtocolError(RobotProtocolError, ValueError):
    """Invalid prepared data/action, also compatible with planner validation."""


class BenchmarkResult(Protocol):
    """Structural contract implemented by the harness's public StepResult."""

    obs: Mapping[str, Any]
    reward: float
    done: bool
    info: Mapping[str, Any]


class BenchmarkSession(Protocol):
    """Public protocol boundary consumed on Session's simulator owner thread.

    start_episode owns reset and recorder initialization; subsequent step calls
    are synchronous. result and steps_used must not step physics or consume RNG.
    A successful physics step increments steps_used even if later observation or
    metric collection fails. cleanup releases the environment and is idempotent.
    """

    async def start_episode(self, task: dict[str, Any], recorder: Any = None) -> None: ...
    def result(self) -> BenchmarkResult: ...
    def step(self, action: dict[str, Any]) -> BenchmarkResult: ...
    def steps_used(self) -> int: ...
    def cleanup(self) -> None: ...


def validate_vlabench_task(task: RobotTask) -> None:
    """Reject incompatible prepared data before importing a simulator."""
    if not isinstance(task, RobotTask):
        raise TypeError("task must be a RobotTask")
    metadata = task.backend_metadata
    expected = {
        "suite": TRACK,
        "protocol": PROTOCOL,
        "action_format": ACTION_FORMAT,
        "source_revision": REVISION,
        "task_order_index": 0,
    }
    if task.benchmark != "vlabench" or task.environment_version != ENVIRONMENT_VERSION:
        raise VLABenchProtocolError("VLABench task must use the pinned environment version")
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise VLABenchProtocolError(f"VLABench {key} must be {value!r}")
    if type(metadata.get("task_order_index")) is not int:
        raise VLABenchProtocolError("VLABench task_order_index must be integer zero")
    if type(metadata.get("task_index")) is not int or not 0 <= metadata["task_index"] < 10:
        raise VLABenchProtocolError("VLABench task_index must be an integer in [0, 10)")
    if not isinstance(metadata.get("task_name"), str) or not metadata["task_name"]:
        raise VLABenchProtocolError("VLABench task_name must be nonempty")
    if (
        type(metadata.get("max_episode_steps")) is not int
        or not 0 < metadata["max_episode_steps"] <= 300
    ):
        raise VLABenchProtocolError("VLABench max_episode_steps must be in [1, 300]")
    digest = metadata.get("track_sha256")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise VLABenchProtocolError("VLABench track_sha256 must identify the official track file")


def action_values(action: RobotAction) -> tuple[float, ...]:
    if not isinstance(action, RobotAction):
        raise TypeError("action must be a RobotAction")
    values = action.arguments.get("values")
    if (
        action.kind != "continuous"
        or isinstance(values, (str, bytes))
        or not isinstance(values, Sequence)
        or len(values) != 7
    ):
        raise RobotProtocolError("VLABench requires a continuous seven-value absolute EE action")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise RobotProtocolError("VLABench actions must contain finite numbers")
    return tuple(float(v) for v in values)
