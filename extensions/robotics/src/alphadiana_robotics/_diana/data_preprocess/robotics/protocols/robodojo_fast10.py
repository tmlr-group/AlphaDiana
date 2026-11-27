"""The frozen RoboDojo Fast subset: group 1, five tasks, layouts 0 and 1.

Every case is the verbatim official case for its task and layout, so a Fast
result keeps the official case identity. Each case runs as one fresh episode at
its exact layout; a native layout replacement is an error, not a substitute.
"""

from . import robodojo_official as official
from .robodojo_contracts import cases_digest, validate_frozen_subset_task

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
    return cases_digest(case_specs())


def validate_task(task):
    validate_frozen_subset_task(
        task,
        protocol=PROTOCOL,
        specs=case_specs(),
        task_horizons=TASK_HORIZONS,
        case_label="Fast RoboDojo",
        outside_message="Case is outside the frozen RoboDojo Fast subset",
        panel_label="Fast RoboDojo",
    )
