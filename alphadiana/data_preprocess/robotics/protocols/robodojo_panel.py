"""CPU-only manifests identifying native source, layouts and support trajectories.

No simulator imports or trajectory pickle deserialization occur here.
"""

import hashlib
import json
import re
from pathlib import Path

from alphacore.environments.robotics.sources import VERSIONS

from alphadiana.data_preprocess.robotics.sources import git_output

from . import robodojo_fast5x50 as fast5x50
from . import robodojo_fast10 as fast10
from . import robodojo_official as official
from .robodojo_contracts import GENERALIZATION_TASKS, ROBODOJO_REVISION, TASK_HORIZONS
from .robodojo_memory import PROTOCOL as MEMORY_PROTOCOL
from .robodojo_memory import case_specs as memory_cases

REVISION = VERSIONS["vla-evaluation-harness"]
SCHEMA = "apollo.robodojo.native_harness.v1"


def canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def file_record(source, path):
    source, path = Path(source).resolve(), Path(path)
    relative = path.relative_to(source).as_posix()
    if not path.is_file():
        raise ValueError(f"Missing RoboDojo asset: {relative}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"path": relative, "sha256": digest.hexdigest()}


def layout_files(source, task, seed):
    directory = Path(source) / "Assets/Eval_Layout/RoboDojo/arx_x5" / str(seed)
    pattern = re.compile(re.escape(task) + r"_(\d+)\.json$")
    indexed = sorted(
        (int(match[1]), path)
        for path in directory.glob(f"{task}_*.json")
        if (match := pattern.fullmatch(path.name))
    )
    if not indexed:
        raise ValueError(f"No RoboDojo layouts found: {task}")
    return [path for _, path in indexed]


def case_specs(eval_seed):
    if type(eval_seed) is not int or eval_seed not in (0, 1, 2):
        raise ValueError("RoboDojo layout group must be 0, 1 or 2")
    for replica, task in enumerate(TASK_HORIZONS):
        for rollout in range(6):
            random = task in GENERALIZATION_TASKS and rollout >= 3
            layout = rollout % 3 if task in GENERALIZATION_TASKS else rollout
            variant = "random" if random else "standard"
            yield dict(
                case_id=f"{task}__{variant}__g{eval_seed}__l{layout}",
                task=task,
                runtime_task=task + ("_random" if random else ""),
                variant=variant,
                replica_id=replica,
                rollout_index=rollout,
                eval_seed=eval_seed,
                layout_id=layout,
                reset_seed=layout,
                simulator_initial_seed=0,
                policy_rng_seed=0,
            )


def case_identity(panel, case):
    identity = {
        k: case[k]
        for k in (
            "case_id",
            "task",
            "runtime_task",
            "variant",
            "eval_seed",
            "layout_id",
            "reset_seed",
            "simulator_initial_seed",
            "policy_rng_seed",
        )
    }
    return dict(
        identity,
        panel_id=panel["panel_id"],
        panel_sha256=panel["panel_sha256"],
        layout_sha256=case["layout"]["sha256"],
    )


def _candidate(source, task, seed, index, path, records):
    trajectories = []
    if task == "imitate_sorting_sequence":
        trajectories = [
            source / "Assets/Traj/RoboDojo" / task / str(seed) / f"{index}.pkl"
        ]
    elif task == "make_kong":
        trajectories = [
            source / "Assets/Traj/RoboDojo/make_kong" / f"{i}.pkl" for i in range(4)
        ]
    elif task == "play_tic_tac_toe":
        trajectories = [
            source / "Assets/Traj/RoboDojo/play_tic_tac_toe" / f"{i}_{j}.pkl"
            for i in range(4)
            for j in range(9)
        ]
    # Static competition trajectories are shared by every layout. Rehash once
    # per manifest verification, never once per candidate or across invocations.
    for p in trajectories:
        if p not in records:
            records[p] = file_record(source, p)
    return dict(
        layout_id=index,
        layout=file_record(source, path),
        native_support_trajectories=[records[p] for p in trajectories],
    )


def native_panel(
    *,
    native_checkout,
    eval_seed,
    panel=None,
    memory=False,
    official_full=False,
    fast=False,
    official_loop=False,
):
    """Build or verify a panel; old session manifests fail closed."""
    source = Path(native_checkout).resolve()
    if git_output(source, "rev-parse", "HEAD") != ROBODOJO_REVISION:
        raise ValueError(f"RoboDojo requires source revision {ROBODOJO_REVISION}")
    if panel is not None:
        if panel.get("schema") != SCHEMA:
            raise ValueError(
                "Regenerate the RoboDojo dataset for the native harness worker"
            )
        memory = panel["panel_id"] == MEMORY_PROTOCOL
        official_full = panel["panel_id"] == official.PROTOCOL
        fast = panel["panel_id"] == fast10.PROTOCOL
        official_loop = panel["panel_id"] == fast5x50.PROTOCOL
    if memory + official_full + fast + official_loop > 1:
        raise ValueError("Select one RoboDojo panel protocol")
    specs = list(
        official.case_specs(eval_seed)
        if official_full
        else fast10.case_specs(eval_seed)
        if fast
        else fast5x50.case_specs(eval_seed)
        if official_loop
        else memory_cases(eval_seed)
        if memory
        else case_specs(eval_seed)
    )
    candidates = {}
    records = {}
    for task in sorted({c["runtime_task"] for c in specs}):
        files = layout_files(source, task, eval_seed)
        candidates[task] = [
            _candidate(source, task, eval_seed, i, p, records)
            for i, p in enumerate(files)
        ]
    cases = []
    for case in specs:
        rows = candidates[case["runtime_task"]]
        if case["layout_id"] >= len(rows):
            raise ValueError(f"Not enough layouts for {case['runtime_task']}")
        cases.append({**case, **rows[case["layout_id"]]})
    # Scan only the source directories involved in environment/config construction.
    files = sorted(
        p
        for name in ("env", "env_cfg", "task/RoboDojo", "utils", "src/eval_client")
        for p in (source / name).rglob("*")
        if p.suffix in {".py", ".yml", ".yaml"}
    )
    measured = dict(
        schema=SCHEMA,
        panel_id=official.PROTOCOL
        if official_full
        else fast10.PROTOCOL
        if fast
        else fast5x50.PROTOCOL
        if official_loop
        else MEMORY_PROTOCOL
        if memory
        else "apollo_robodojo_panel60_v2",
        eval_seed=eval_seed,
        native_source_commit=ROBODOJO_REVISION,
        harness_revision=REVISION,
        native_source_files=[file_record(source, p) for p in files],
        cases=cases,
        layout_candidates=candidates,
        invalid_layout_policy="native harness reset skips failed layouts; record actual layout",
    )
    measured["panel_sha256"] = canonical_sha256(measured)
    if panel is not None and panel != measured:
        raise ValueError(
            "RoboDojo frozen panel/source/assets changed; regenerate explicitly"
        )
    return measured
