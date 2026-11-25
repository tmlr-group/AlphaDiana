"""The frozen RoboDojo Fast subset: group 1, five tasks, layouts 0 and 1.

Every case is the verbatim official case for its task and layout, so a Fast
result keeps the official case identity. Each case runs as one fresh episode at
its exact layout; a native layout replacement is an error, not a substitute.
"""

import hashlib
import json
from collections.abc import Mapping

from . import robodojo_official as official

PROTOCOL = "robodojo_fast10_v1"
EVAL_SEED = 1
# T3, T5, T6, T8 and T10 of docs/domains/robotics/eval_setting.md in AlphaApollo.
TASKS = (
    "arrange_largest_number",
    "classify_objects",
    "build_tower",
    "fold_clothes",
    "cover_blocks",
)
LAYOUTS = (0, 1)
# Pre-registered Fast decoding (eval_setting.md): predict 50 actions, execute
# 10, then query the policy again. The official Pi0.5 client executes all 50;
# that loop is a separate diagnostic, never the Fast result.
PREDICTION_HORIZON = 50
REPLAN_STEPS = 10
TASK_HORIZONS = {name: official.TASK_HORIZONS[name] for name in TASKS}
# Pinned digest of the ordered case list; a changed catalog must change PROTOCOL.
CASES_SHA256 = "1755890d625a9c31f074becd9a5a688c175dc3defba1d304eb48ab5bb17e013f"


def case_specs(eval_seed=EVAL_SEED):
    if type(eval_seed) is not int or eval_seed != EVAL_SEED:
        raise ValueError("The RoboDojo Fast subset uses layout group 1")
    for task in TASKS:
        for layout in LAYOUTS:
            yield official.case_spec(official.TASK_NAMES.index(task), layout, eval_seed)


def cases_sha256():
    return hashlib.sha256(
        json.dumps(list(case_specs()), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate_task(task):
    from .robodojo_contracts import ROBODOJO_REVISION

    meta = task.backend_metadata
    case = meta.get("case", {})
    if not isinstance(case, Mapping):
        raise ValueError("Fast RoboDojo case must be a mapping")
    matches = [spec for spec in case_specs() if spec["case_id"] == case.get("case_id")]
    if len(matches) != 1:
        raise ValueError("Case is outside the frozen RoboDojo Fast subset")
    expected = matches[0]
    name = expected["task"]
    if (
        task.benchmark != "robodojo"
        or task.environment_version != ROBODOJO_REVISION
        or meta.get("source_revision") != ROBODOJO_REVISION
        or meta.get("protocol") != PROTOCOL
        or meta.get("suite") != "robodojo"
        or type(meta.get("task_index")) is not int
        or meta["task_index"] != expected["replica_id"]
        or meta.get("task_name") != name
        or meta.get("native_task") != expected["runtime_task"]
        or type(meta.get("max_episode_steps")) is not int
        or meta["max_episode_steps"] != TASK_HORIZONS[name]
        or any(
            type(case.get(k)) is not type(v) or case[k] != v
            for k, v in expected.items()
        )
        or meta.get("extra_episode_steps", 0) != 0
    ):
        raise ValueError("Fast RoboDojo case differs from its frozen catalog")
    digest = meta.get("panel_sha256", "")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Fast RoboDojo panel requires a SHA256 identity")
