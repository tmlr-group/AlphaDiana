"""DIAGNOSTIC ONLY: the five Fast tasks' complete official group-1 streams.

The Direct VLA gate compares Apollo's Direct path with the official evaluator
(``rd-sim eval <task> native 1``) task by task. This catalog is exactly what the
official evaluator runs for the Fast tasks: official cases for rollouts 0..49 in
layout group 1, including the random variants of generalization tasks, decoded
by the official Pi0.5 client loop (execute each whole 50-action chunk). Each case
runs as one fresh Direct episode. It is never the Fast result or its control.
"""

from . import robodojo_fast10 as fast10
from . import robodojo_official as official
from .robodojo_contracts import cases_digest, validate_frozen_subset_task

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
    return cases_digest(case_specs())


def validate_task(task):
    validate_frozen_subset_task(
        task,
        protocol=PROTOCOL,
        specs=case_specs(),
        task_horizons=TASK_HORIZONS,
        case_label="Official-loop RoboDojo",
        outside_message="Case is outside the Fast official-loop diagnostic",
        panel_label="Official-loop RoboDojo",
    )
