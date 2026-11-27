"""Pinned RoboDojo panel identities; no simulator imports or task-state exposure."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping

from alphacore.environments.robotics.schemas import (
    RobotActionComponent,
    RobotActionLayout,
)

from alphadiana.data_preprocess.robotics.sources import VERSIONS

ROBODOJO_REVISION = VERSIONS["robodojo"]
OPENPI_REVISION = VERSIONS["robodojo-openpi"]
PROTOCOL = "apollo_robodojo_panel60_v2"
# Order: the existing ten-task diagnostic panel. Horizons: each
# pinned task/RoboDojo/tasks/<task>.py's step_lim, also checked at preparation.
TASK_HORIZONS = {
    "organize_table": 1000,
    "classify_objects_by_language": 1100,
    "imitate_sorting_sequence": 1600,
    "arrange_largest_number": 1050,
    "pack_objects_into_box": 1300,
    "classify_objects": 1100,
    "build_tower": 1050,
    "make_kong": 600,
    "fold_clothes": 500,
    "put_bottles_into_dustbin": 700,
}
GENERALIZATION_TASKS = {
    "arrange_largest_number",
    "pack_objects_into_box",
    "fold_clothes",
}
ACTION_LAYOUT = RobotActionLayout(
    layout_id="robodojo_arx_x5_joint_14d_v1",
    action_kind="joint_position",
    controller_type="ARX_X5",
    control_mode="absolute_joint_position",
    components=tuple(
        component
        for arm in ("left", "right")
        for component in (
            RobotActionComponent(
                f"{arm}_joints", 6, "absolute_joint_position", "rad", "robot_joint"
            ),
            RobotActionComponent(
                f"{arm}_gripper",
                1,
                "continuous_opening",
                "normalized",
                "gripper",
                (0, 1),
            ),
        )
    ),
    robot_ids=("left", "right"),
    end_effector_ids=("left", "right"),
)


def cases_digest(specs: Iterable[Mapping[str, object]]) -> str:
    """Return the canonical SHA-256 hex digest for an ordered RoboDojo case list."""
    return hashlib.sha256(
        json.dumps(list(specs), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def require_panel_sha256(meta: Mapping[str, object], message: str) -> None:
    """Validate that ``meta['panel_sha256']`` is a 64-char lowercase hex digest."""
    digest = meta.get("panel_sha256", "")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError(message)


def validate_frozen_subset_task(
    task,
    *,
    protocol: str,
    specs: Iterable[Mapping[str, object]],
    task_horizons: Mapping[str, int],
    case_label: str,
    outside_message: str,
    panel_label: str,
) -> None:
    """Validate a task belonging to a frozen subset of official RoboDojo cases."""
    meta = task.backend_metadata
    case = meta.get("case", {})
    if not isinstance(case, Mapping):
        raise ValueError(f"{case_label} case must be a mapping")
    matches = [spec for spec in specs if spec["case_id"] == case.get("case_id")]
    if len(matches) != 1:
        raise ValueError(outside_message)
    expected = matches[0]
    name = expected["task"]
    if (
        task.benchmark != "robodojo"
        or task.environment_version != ROBODOJO_REVISION
        or meta.get("source_revision") != ROBODOJO_REVISION
        or meta.get("protocol") != protocol
        or meta.get("suite") != "robodojo"
        or type(meta.get("task_index")) is not int
        or meta["task_index"] != expected["replica_id"]
        or meta.get("task_name") != name
        or meta.get("native_task") != expected["runtime_task"]
        or type(meta.get("max_episode_steps")) is not int
        or meta["max_episode_steps"] != task_horizons[name]
        or any(
            type(case.get(k)) is not type(v) or case[k] != v
            for k, v in expected.items()
        )
        or meta.get("extra_episode_steps", 0) != 0
    ):
        raise ValueError(f"{case_label} case differs from its frozen catalog")
    require_panel_sha256(meta, f"{panel_label} panel requires a SHA256 identity")


def validate_robodojo_task(task):
    """Check every prepared case before acquiring an expensive worker."""
    from . import robodojo_fast5x50 as fast5x50
    from . import robodojo_fast10 as fast10
    from . import robodojo_memory as memory_panel
    from . import robodojo_official as official

    extra_steps = task.backend_metadata.get("extra_episode_steps", 0)
    if type(extra_steps) is not int or extra_steps < 0:
        raise ValueError("RoboDojo extra_episode_steps must be a nonnegative integer")
    if task.backend_metadata.get("protocol") == official.PROTOCOL:
        return official.validate_task(task)
    if task.backend_metadata.get("protocol") == fast10.PROTOCOL:
        return fast10.validate_task(task)
    if task.backend_metadata.get("protocol") == fast5x50.PROTOCOL:
        return fast5x50.validate_task(task)
    if task.backend_metadata.get("protocol") == memory_panel.PROTOCOL:
        if extra_steps:
            raise ValueError(
                "extra_episode_steps is not supported by the memory comparison"
            )
        return memory_panel.validate_task(task)
    meta = task.backend_metadata
    if (
        task.benchmark != "robodojo"
        or task.environment_version != ROBODOJO_REVISION
        or meta.get("source_revision") != ROBODOJO_REVISION
        or meta.get("protocol") != PROTOCOL
        or meta.get("suite") != "robodojo"
    ):
        raise ValueError("RoboDojo requires the pinned panel60 prepared task protocol")
    index = meta.get("task_index")
    if type(index) is not int or not 0 <= index < len(TASK_HORIZONS):
        raise ValueError("RoboDojo task index is outside the panel catalog")
    name = tuple(TASK_HORIZONS)[index]
    case = meta.get("case", {})
    if not isinstance(case, Mapping):
        raise ValueError("RoboDojo case must be a mapping")
    rollout = case.get("rollout_index")
    if type(rollout) is not int or not 0 <= rollout < 6:
        raise ValueError("RoboDojo rollout index must be in [0,5]")
    random = name in GENERALIZATION_TASKS and rollout >= 3
    layout = rollout % 3 if name in GENERALIZATION_TASKS else rollout
    expected = {
        "task": name,
        "replica_id": index,
        "runtime_task": name + ("_random" if random else ""),
        "variant": "random" if random else "standard",
        "layout_id": layout,
        "reset_seed": layout,
        "simulator_initial_seed": 0,
        "policy_rng_seed": 0,
    }
    if any(case.get(k) != v for k, v in expected.items()):
        raise ValueError("RoboDojo case differs from its task/variant/layout catalog")
    if type(case.get("eval_seed")) is not int or case["eval_seed"] not in (0, 1, 2):
        raise ValueError("RoboDojo eval_seed selects published group 0, 1 or 2")
    expected_id = f"{name}__{expected['variant']}__g{case['eval_seed']}__l{layout}"
    if case.get("case_id") != expected_id:
        raise ValueError("RoboDojo case_id differs from its task/variant/group/layout")
    if (
        meta.get("task_name") != name
        or meta.get("native_task") != expected["runtime_task"]
        or type(meta.get("max_episode_steps")) is not int
        or meta["max_episode_steps"] != TASK_HORIZONS[name] + extra_steps
    ):
        raise ValueError(
            "RoboDojo task name or native horizon differs from the catalog"
        )
    require_panel_sha256(meta, "RoboDojo requires panel_sha256")
