"""Native robotics task catalogs, independent of simulator and model runtimes."""

from __future__ import annotations

import hashlib
import json
from importlib.resources import files

from .base import RoboticsBenchmark

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.benchmarks.robotics._catalogs import CATALOGS, catalog_bytes
from alphadiana.benchmarks.robotics.robodojo import (
    RoboDojoBenchmark as RoboDojoBenchmark,
)
from alphadiana.data_preprocess.robotics.protocols.libero import (
    LIBEROPRO_SUITES as LIBEROPRO_SUITES,
)
from alphadiana.data_preprocess.robotics.protocols.libero import SUITE_HORIZONS

LIBEROPRO_HORIZONS = {
    suite: SUITE_HORIZONS[suite]
    for suite in ("libero_goal", "libero_spatial", "libero_10", "libero_object")
}
ROBOCASA_TASK_GROUPS = ("atomic_seen", "composite_seen", "composite_unseen")
# Each LIBERO-Pro task ships 50 initial states, one per official episode.
LIBEROPRO_EPISODES_PER_TASK = 50
LIBERO_HORIZONS = {**LIBEROPRO_HORIZONS, "libero_90": SUITE_HORIZONS["libero_90"]}


def robocasa_catalog(source_revision: str | None = None) -> tuple[str, list[dict]]:
    """Resolve a supported prepared catalog without importing a simulator.

    The older issue613 catalog is explicit: selecting it never changes the
    default benchmark or silently admits an arbitrary source revision.
    """
    root = files("alphadiana.data_preprocess.robotics").joinpath("snapshots")
    for name in ("robocasa365_target50", "robocasa365_target50_issue613"):
        metadata = json.loads(root.joinpath(name + ".meta.json").read_text())
        revision = metadata["upstream_pins"]["robocasa"]
        if source_revision is None or source_revision == revision:
            content = root.joinpath(name + ".jsonl").read_bytes()
            if hashlib.sha256(content).hexdigest() != metadata["sha256"]:
                raise ValueError("RoboCasa catalog differs from its prepared digest")
            rows = [json.loads(line) for line in content.decode("utf-8").splitlines()]
            indices = dict.fromkeys(ROBOCASA_TASK_GROUPS, 0)
            for row in rows:
                row["task_index"] = indices[row["suite"]]
                indices[row["suite"]] += 1
            return revision, rows
    raise ValueError("Unsupported RoboCasa source_revision")


def _stream_settings(
    config: dict,
    selection_fields: set[str],
    max_episodes: int | None = None,
    *,
    default_seed: int = 7,
) -> tuple[int, int]:
    """Reject unknown fields and return the simulator seed and episodes per task."""
    if not isinstance(config, dict):
        raise ValueError("benchmark.config must be a mapping")
    unknown = set(config) - selection_fields - {"seed", "episodes"}
    if unknown:
        raise ValueError(f"Unsupported benchmark.config fields: {sorted(unknown)}")
    seed = config.get("seed", default_seed)
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("benchmark.config.seed must be an integer in [0, 2**32)")
    episodes = config.get("episodes", 1)
    if (
        type(episodes) is not int
        or episodes < 1
        or (max_episodes and episodes > max_episodes)
    ):
        limit = f" in 1..{max_episodes}" if max_episodes else " >= 1"
        raise ValueError(f"benchmark.config.episodes must be an integer{limit}")
    return seed, episodes


def _episode_tasks(
    stream: dict, stream_id: str, problem: str, category: str, episodes: int
) -> list[BenchmarkTask]:
    """One task per episode of a stream, in the order the worker runs them."""
    return [
        BenchmarkTask(
            task_id=f"{stream_id}-episode-{index:03d}",
            problem=problem,
            ground_truth=True,
            metadata={
                "category": category,
                "robotics": {
                    **stream,
                    "episode_count": episodes,
                    "episode_index": index,
                },
            },
        )
        for index in range(episodes)
    ]


def _selection(
    config: dict, key: str, allowed: tuple, default: list | None = None
) -> list:
    values = config.get(key, list(allowed) if default is None else default)
    if not isinstance(values, list) or not values:
        raise ValueError(f"benchmark.config.{key} must be a nonempty list")
    value_type = type(allowed[0])
    if any(type(value) is not value_type for value in values):
        raise ValueError(
            f"benchmark.config.{key} must contain only {value_type.__name__} values"
        )
    if len(set(values)) != len(values):
        raise ValueError(f"benchmark.config.{key} contains duplicate selections")
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValueError(f"Unknown benchmark.config.{key}: {sorted(unknown)}")
    return values


def _catalog(name: str) -> list[dict]:
    text = (
        catalog_bytes(name).decode("utf-8")
        if name in CATALOGS
        else files(__package__).joinpath(name).read_text(encoding="utf-8")
    )
    return [json.loads(line) for line in text.splitlines()]


class LiberoProBenchmark(RoboticsBenchmark):
    """The 160 tasks in LIBERO-Pro's 16 published perturbation cells.

    Config keys:
        suites: cells to run, e.g. ``libero_10_task`` (default: all 16)
        task_indices: upstream task indices 0-9 within each cell (default: all)
        episodes: episodes per task, run in order from 0 (default: 1, at most 50)
        seed: simulator seed (default: 7)
        initial_state_start: first state of the contiguous stream (default: 0)
        extra_episode_steps: policy steps added to the native horizon (default: 0)
    """

    name = "liberopro"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed, episodes = _stream_settings(
            config,
            {"suites", "task_indices", "initial_state_start", "extra_episode_steps"},
            LIBEROPRO_EPISODES_PER_TASK,
        )
        initial_state_start = config.get("initial_state_start", 0)
        if (
            type(initial_state_start) is not int
            or initial_state_start < 0
            or initial_state_start + episodes > LIBEROPRO_EPISODES_PER_TASK
        ):
            raise ValueError(
                "benchmark.config.initial_state_start must select consecutive "
                "initial states within 0..49"
            )
        extra_steps = config.get("extra_episode_steps", 0)
        if type(extra_steps) is not int or extra_steps < 0:
            raise ValueError(
                "benchmark.config.extra_episode_steps must be a nonnegative integer"
            )
        suites = _selection(config, "suites", LIBEROPRO_SUITES)
        indices = _selection(config, "task_indices", tuple(range(10)))
        # The worker refuses a runtime whose task files differ from these.
        assets = {
            (row["suite"], row["task_index"]): row["asset_sha256"]
            for row in _catalog("liberopro_assets.jsonl")
        }
        tasks = []
        for row in _catalog("liberopro_task_catalog.jsonl"):
            if row["suite"] not in suites or row["task_index"] not in indices:
                continue
            base, perturbation = row["suite"].rsplit("_", 1)
            stream = {
                "benchmark": self.name,
                **row,
                "horizon": LIBEROPRO_HORIZONS[base] + extra_steps,
                "seed": seed,
                "asset_sha256": assets[row["suite"], row["task_index"]],
            }
            stream_id = (
                f"liberopro-{row['suite']}-task-{row['task_index']:03d}-seed-{seed}"
            )
            if initial_state_start:
                stream["initial_state_start"] = initial_state_start
                stream_id += f"-initial-{initial_state_start:03d}"
            if extra_steps:
                stream["extra_episode_steps"] = extra_steps
                stream_id += f"-horizon-{stream['horizon']}"
            # Not the policy prompt: perturbed BDDL language can differ from the
            # task name, so the worker reads it at reset.
            problem = (
                f"Execute LIBERO-Pro task {row['task_name']} in suite {row['suite']}."
            )
            tasks += _episode_tasks(stream, stream_id, problem, perturbation, episodes)
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


class LiberoBenchmark(RoboticsBenchmark):
    """The 130 tasks in the five pinned LIBERO suites, in catalog order."""

    name = "libero"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed, episodes = _stream_settings(config, {"suites", "task_indices"}, 50)
        catalog = _catalog("libero_task_catalog.jsonl")
        suites = _selection(
            config, "suites", tuple(dict.fromkeys(row["suite"] for row in catalog))
        )
        selected = {}
        for suite in suites:
            indices = tuple(
                row["task_index"] for row in catalog if row["suite"] == suite
            )
            selected[suite] = _selection(config, "task_indices", indices)
        tasks = []
        for row in catalog:
            suite = row["suite"]
            if suite not in selected or row["task_index"] not in selected[suite]:
                continue
            stream = {
                "benchmark": self.name,
                **row,
                "seed": seed,
                "horizon": LIBERO_HORIZONS[suite],
            }
            stream_id = f"libero-{suite}-task-{row['task_index']:03d}-seed-{seed}"
            tasks += _episode_tasks(
                stream,
                stream_id,
                f"Execute LIBERO task {row['task_name']} in suite {suite}.",
                suite,
                episodes,
            )
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


def robodojo_panel_tasks(config: dict) -> list[BenchmarkTask]:
    """Expand an explicit native diagnostic panel or the official 42-task stream."""
    from alphadiana.data_preprocess.robotics.protocols import (
        robodojo_fast10,
        robodojo_memory,
        robodojo_official,
    )
    from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
        PROTOCOL,
        TASK_HORIZONS,
    )
    from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import (
        REVISION,
        case_specs,
    )

    if not isinstance(config, dict):
        raise ValueError("benchmark.config must be a mapping")
    panel = config.get("panel", "panel60")
    if panel not in ("panel60", "memory60", "official", "fast10"):
        raise ValueError(
            "benchmark.config.panel must be panel60, memory60, official or fast10"
        )
    memory = panel == "memory60"
    official = panel == "official"
    fast = panel == "fast10"
    count = 50 if official else 15 if memory else 2 if fast else 6
    settings = {"episodes": count, **config}
    seed, episodes = _stream_settings(
        settings,
        {"panel", "task_names"},
        count,
        default_seed=robodojo_fast10.EVAL_SEED if fast else 0,
    )
    if fast and episodes != count:
        raise ValueError("The RoboDojo Fast subset runs both layouts of each task")
    # These shared generators own variant, layout, reset and policy-seed rules.
    cases = list(
        robodojo_official.case_specs(seed)
        if official
        else robodojo_fast10.case_specs(seed)
        if fast
        else robodojo_memory.case_specs(seed)
        if memory
        else case_specs(seed)
    )
    horizons = (
        robodojo_official.TASK_HORIZONS
        if official
        else robodojo_fast10.TASK_HORIZONS
        if fast
        else robodojo_memory.TASK_HORIZONS
        if memory
        else TASK_HORIZONS
    )
    names = _selection(config, "task_names", tuple(horizons))
    tasks = []
    for case in cases:
        name, index = case["task"], case["rollout_index"]
        if name not in names or index >= episodes:
            continue
        stream = dict(
            benchmark="robodojo",
            suite="robodojo",
            task_name=name,
            task_index=case["replica_id"],
            horizon=horizons[name],
            seed=seed,
            protocol=robodojo_official.PROTOCOL
            if official
            else robodojo_fast10.PROTOCOL
            if fast
            else robodojo_memory.PROTOCOL
            if memory
            else PROTOCOL,
            harness_revision=REVISION,
            case=case,
            episode_count=episodes,
            episode_index=index,
        )
        tasks.append(
            BenchmarkTask(
                task_id=f"robodojo-{panel}-{case['case_id']}-episode-{index:03d}",
                problem=f"Execute RoboDojo task {name} with layout group {seed}.",
                ground_truth=True,
                metadata={"category": panel, "robotics": stream},
            )
        )
    return tasks


class RoboCasaBenchmark(RoboticsBenchmark):
    """The official RoboCasa365 target50 tasks and their registry horizons.

    Config keys:
        task_names: tasks to run (mutually exclusive with ``task_groups``)
        task_groups: ``target50`` (default) or any of atomic_seen,
            composite_seen, composite_unseen
        split: scene split, ``pretrain`` (default, as in the OpenPI evaluator)
            or ``target``
        episodes: episodes per task, run in order from 0 (default: 1)
        seed: simulator seed (default: 7)
        source_revision: explicit supported catalog revision (default: current)
        extra_episode_steps: steps added to each native horizon (default: 0)
    """

    name = "robocasa"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed, episodes = _stream_settings(
            config,
            {
                "task_names",
                "task_groups",
                "split",
                "source_revision",
                "extra_episode_steps",
            },
        )
        extra_steps = config.get("extra_episode_steps", 0)
        if type(extra_steps) is not int or extra_steps < 0:
            raise ValueError(
                "benchmark.config.extra_episode_steps must be a nonnegative integer"
            )
        requested_revision = config.get("source_revision")
        if "source_revision" in config and not isinstance(requested_revision, str):
            raise ValueError(
                "benchmark.config.source_revision must be a supported revision"
            )
        source_revision, catalog = robocasa_catalog(requested_revision)
        split = config.get("split", "pretrain")
        if split not in ("pretrain", "target"):
            raise ValueError("benchmark.config.split must be pretrain or target")
        if "task_names" in config:
            if "task_groups" in config:
                raise ValueError("Provide task_names or task_groups, not both")
            names = _selection(
                config, "task_names", tuple(row["task_name"] for row in catalog)
            )
            rows = [row for row in catalog if row["task_name"] in names]
        else:
            groups = _selection(
                config,
                "task_groups",
                ("target50", *ROBOCASA_TASK_GROUPS),
                default=["target50"],
            )
            if "target50" in groups:
                if len(groups) > 1:
                    raise ValueError(
                        "task_groups target50 already contains every other group"
                    )
                groups = ROBOCASA_TASK_GROUPS
            rows = [row for row in catalog if row["suite"] in groups]
        tasks = []
        for row in rows:
            stream = {
                "benchmark": self.name,
                "suite": row["suite"],
                "task_name": row["task_name"],
                "horizon": row["horizon"] + extra_steps,
                "seed": seed,
                "split": split,
            }
            stream_id = f"robocasa-{row['task_name']}-{split}-seed-{seed}"
            if "source_revision" in config:
                stream["source_revision"] = source_revision
                stream_id += f"-source-{source_revision}"
            if extra_steps:
                stream["extra_episode_steps"] = extra_steps
                stream_id += f"-horizon-{stream['horizon']}"
            problem = f"Execute RoboCasa task {row['task_name']} with split={split}."
            tasks += _episode_tasks(stream, stream_id, problem, row["suite"], episodes)
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


BenchmarkRegistry.register("liberopro", LiberoProBenchmark)
BenchmarkRegistry.register("robocasa", RoboCasaBenchmark)
BenchmarkRegistry.register("libero", LiberoBenchmark)
