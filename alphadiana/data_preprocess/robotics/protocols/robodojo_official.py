"""All 42 native tasks, with 50 rollout slots per published layout group.

Task membership follows the pinned harness eval.yaml; horizons are verified
against the pinned RoboDojo task modules during preparation. Training seed is
a checkpoint identity, separate from the layout group selected here.
"""

from collections.abc import Mapping

PROTOCOL = "robodojo_official_v1"
DIMENSIONS = {
    "generalization": {
        "stack_bowls": 800,
        "push_T": 600,
        "pack_objects_into_box": 1300,
        "fold_clothes": 500,
        "hang_mugs": 800,
        "sweep_blocks": 1000,
        "pour_liquid_into_cup": 400,
        "make_toast": 1400,
        "arrange_largest_number": 1050,
        "sort_nesting_dolls_by_size": 1050,
        "store_laptop_and_headphones": 800,
        "stack_blocks": 550,
    },
    "open": {
        "align_blocks": 200,
        "solve_equation": 300,
        "stack_blocks_by_language": 400,
        "general_pickup": 200,
        "classify_objects_by_language": 1100,
        "pick_from_conveyor_by_image": 700,
        "store_tools_in_toolbox": 900,
        "pour_by_language": 800,
    },
    "memory": {
        "cover_blocks": 800,
        "match_and_pick_from_conveyor": 700,
        "swap_T": 400,
        "press_by_number": 700,
        "swap_blocks": 700,
        "imitate_sorting_sequence": 1600,
    },
    "precision": {
        "fasten_screws": 1900,
        "insert_tubes": 500,
        "plug_in_charger": 400,
        "pour_balls_into_vase": 600,
        "play_Xylophone": 500,
        "deposit_coin": 300,
        "insert_key": 300,
        "build_tower": 1050,
    },
    "long_horizon": {
        "put_bottles_into_dustbin": 700,
        "classify_objects": 1100,
        "fill_pen_holder": 1100,
        "fill_egg_holder": 700,
        "organize_table": 1000,
        "play_stacking_toy": 1200,
        "make_kong": 600,
        "play_tic_tac_toe": 1100,
    },
}
TASK_HORIZONS = {
    name: horizon for tasks in DIMENSIONS.values() for name, horizon in tasks.items()
}
TASK_NAMES = tuple(TASK_HORIZONS)
GENERALIZATION_TASKS = frozenset(DIMENSIONS["generalization"])


def case_spec(task_index, rollout, eval_seed):
    if type(eval_seed) is not int or eval_seed not in (0, 1, 2):
        raise ValueError("RoboDojo layout group must be 0, 1 or 2")
    if type(task_index) is not int or not 0 <= task_index < len(TASK_NAMES):
        raise ValueError("Official RoboDojo task index must be in [0,41]")
    if type(rollout) is not int or not 0 <= rollout < 50:
        raise ValueError("Official RoboDojo rollout index must be in [0,49]")
    task = TASK_NAMES[task_index]
    random = task in GENERALIZATION_TASKS and rollout >= 25
    layout = rollout % 25 if task in GENERALIZATION_TASKS else rollout
    variant = "random" if random else "standard"
    return dict(
        case_id=f"{task}__{variant}__g{eval_seed}__l{layout}",
        task=task,
        runtime_task=task + ("_random" if random else ""),
        variant=variant,
        replica_id=task_index,
        rollout_index=rollout,
        eval_seed=eval_seed,
        layout_id=layout,
        reset_seed=layout,
        simulator_initial_seed=0,
        policy_rng_seed=0,
    )


def case_specs(eval_seed=0):
    for index in range(len(TASK_NAMES)):
        for rollout in range(50):
            yield case_spec(index, rollout, eval_seed)


def validate_task(task):
    from .robodojo_contracts import ROBODOJO_REVISION

    meta = task.backend_metadata
    case = meta.get("case", {})
    if not isinstance(case, Mapping):
        raise ValueError("Official RoboDojo case must be a mapping")
    index = meta.get("task_index")
    rollout = case.get("rollout_index")
    if type(index) is not int or not 0 <= index < len(TASK_HORIZONS):
        raise ValueError("Official RoboDojo task index must be in [0,41]")
    if type(rollout) is not int or not 0 <= rollout < 50:
        raise ValueError("Official RoboDojo rollout index must be in [0,49]")
    seed = case.get("eval_seed")
    expected = case_spec(index, rollout, seed)
    name = expected["task"]
    if (
        task.benchmark != "robodojo"
        or task.environment_version != ROBODOJO_REVISION
        or meta.get("source_revision") != ROBODOJO_REVISION
        or meta.get("protocol") != PROTOCOL
        or meta.get("suite") != "robodojo"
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
        raise ValueError("Official RoboDojo case differs from its frozen catalog")
    digest = meta.get("panel_sha256", "")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Official RoboDojo panel requires a SHA256 identity")
