"""Four-task, 15-layout comparison with the harness Memory reproduction.

The case catalog is separate from the ten-task diagnostic panel. Both use the
same native harness worker and CPU-only manifest builder.
"""

PROTOCOL = "robodojo_harness_memory60_v1"
TASK_HORIZONS = {
    "cover_blocks": 800,
    "match_and_pick_from_conveyor": 700,
    "swap_T": 400,
    "imitate_sorting_sequence": 1600,
}


def case_specs(eval_seed=0):
    if type(eval_seed) is not int or eval_seed != 0:
        raise ValueError("The harness Memory comparison requires layout group 0")
    for replica, task in enumerate(TASK_HORIZONS):
        for layout in range(15):
            yield dict(
                case_id=f"{task}__standard__g0__l{layout}",
                task=task,
                runtime_task=task,
                variant="standard",
                replica_id=replica,
                rollout_index=layout,
                eval_seed=0,
                layout_id=layout,
                reset_seed=layout,
                simulator_initial_seed=0,
                policy_rng_seed=0,
            )


def validate_task(task):
    from .robodojo_contracts import ROBODOJO_REVISION

    meta = task.backend_metadata
    case = meta.get("case", {})
    index = meta.get("task_index")
    rollout = case.get("rollout_index")
    if type(index) is not int or not 0 <= index < 4:
        raise ValueError("Memory task index must be in [0,3]")
    if type(rollout) is not int or not 0 <= rollout < 15:
        raise ValueError("Memory rollout index must be in [0,14]")
    expected = list(case_specs())[index * 15 + rollout]
    name = expected["task"]
    if (
        task.benchmark != "robodojo"
        or task.environment_version != ROBODOJO_REVISION
        or meta.get("source_revision") != ROBODOJO_REVISION
        or meta.get("protocol") != PROTOCOL
        or meta.get("suite") != "robodojo"
        or meta.get("task_name") != name
        or meta.get("native_task") != name
        or meta.get("max_episode_steps") != TASK_HORIZONS[name]
        or any(case.get(k) != v for k, v in expected.items())
    ):
        raise ValueError("Memory case differs from the frozen comparison catalog")
    digest = meta.get("panel_sha256", "")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Memory panel requires a SHA256 identity")
