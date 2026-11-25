"""DIAGNOSTIC ONLY: the five Fast tasks' complete official group-1 streams.

The Direct VLA gate compares Apollo's Direct path with the official evaluator
(``rd-sim eval <task> native 1``) task by task. This catalog is exactly what the
official evaluator runs for the Fast tasks: official cases for rollouts 0..49 in
layout group 1, including the random variants of generalization tasks, decoded
by the official Pi0.5 client loop (execute each whole 50-action chunk). Each case
runs as one fresh Direct episode. It is never the Fast result or its control.
"""

import hashlib
import json
from collections.abc import Mapping

from . import robodojo_fast10 as fast10
from . import robodojo_official as official

PROTOCOL = "robodojo_fast5x50_officialloop_v1"
EVAL_SEED = 1
TASKS = fast10.TASKS
ROLLOUTS = range(50)
TASK_HORIZONS = fast10.TASK_HORIZONS
PREDICTION_HORIZON = 50
REPLAN_STEPS = 50
# Pinned digest of the ordered case list; a changed catalog must change PROTOCOL.
CASES_SHA256 = "76ddd3718a5ab2b99f42b14ad0d24165501baf625b6d70a7deb59658c1fc167a"


def case_specs(eval_seed=EVAL_SEED):
    if type(eval_seed) is not int or eval_seed != EVAL_SEED:
        raise ValueError("The Fast official-loop diagnostic uses layout group 1")
    for task in TASKS:
        for rollout in ROLLOUTS:
            yield official.case_spec(
                official.TASK_NAMES.index(task), rollout, eval_seed
            )


def cases_sha256():
    return hashlib.sha256(
        json.dumps(list(case_specs()), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate_task(task):
    from .robodojo_contracts import ROBODOJO_REVISION

    meta = task.backend_metadata
    case = meta.get("case", {})
    if not isinstance(case, Mapping):
        raise ValueError("Official-loop RoboDojo case must be a mapping")
    matches = [spec for spec in case_specs() if spec["case_id"] == case.get("case_id")]
    if len(matches) != 1:
        raise ValueError("Case is outside the Fast official-loop diagnostic")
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
        raise ValueError("Official-loop RoboDojo case differs from its frozen catalog")
    digest = meta.get("panel_sha256", "")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Official-loop RoboDojo panel requires a SHA256 identity")
