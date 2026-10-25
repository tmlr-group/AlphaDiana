"""LIBERO-Pro and RoboCasa365 task catalogs; no simulator or policy is imported."""

from __future__ import annotations

import json
from importlib.resources import files

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.engine.components import BenchmarkRegistry

LIBEROPRO_HORIZONS = {
    "libero_goal": 300,
    "libero_spatial": 220,
    "libero_10": 520,
    "libero_object": 280,
}
LIBEROPRO_SUITES = tuple(
    f"{base}_{perturbation}"
    for base in LIBEROPRO_HORIZONS
    for perturbation in ("object", "swap", "lan", "task")
)
ROBOCASA_TASK_GROUPS = ("atomic_seen", "composite_seen", "composite_unseen")


def _seed(config: dict, selection_fields: set[str]) -> int:
    """Reject unknown fields and return the simulator seed."""
    if not isinstance(config, dict):
        raise ValueError("benchmark.config must be a mapping")
    unknown = set(config) - selection_fields - {"seed"}
    if unknown:
        raise ValueError(f"Unsupported benchmark.config fields: {sorted(unknown)}")
    seed = config.get("seed", 7)
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("benchmark.config.seed must be an integer in [0, 2**32)")
    return seed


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
    text = files(__package__).joinpath(name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


class LiberoProBenchmark(Benchmark):
    """The 160 tasks in LIBERO-Pro's 16 published perturbation cells.

    Config keys:
        suites: cells to run, e.g. ``libero_10_task`` (default: all 16)
        task_indices: upstream task indices 0-9 within each cell (default: all)
        seed: simulator seed (default: 7)
    """

    name = "liberopro"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed = _seed(config, {"suites", "task_indices"})
        suites = _selection(config, "suites", LIBEROPRO_SUITES)
        indices = _selection(config, "task_indices", tuple(range(10)))
        tasks = []
        for row in _catalog("liberopro_task_catalog.jsonl"):
            if row["suite"] not in suites or row["task_index"] not in indices:
                continue
            base, perturbation = row["suite"].rsplit("_", 1)
            episode = {
                "benchmark": self.name,
                **row,
                "horizon": LIBEROPRO_HORIZONS[base],
                "seed": seed,
                "episode_index": 0,
            }
            tasks.append(
                BenchmarkTask(
                    task_id=(
                        f"liberopro-{row['suite']}-task-{row['task_index']:03d}"
                        f"-seed-{seed}-episode-000"
                    ),
                    # Not the policy prompt: perturbed BDDL language can differ
                    # from the task name, so the worker reads it at reset.
                    problem=f"Execute LIBERO-Pro task {row['task_name']} in suite {row['suite']}.",
                    ground_truth=True,
                    metadata={"category": perturbation, "robotics": episode},
                )
            )
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


class RoboCasaBenchmark(Benchmark):
    """The official RoboCasa365 target50 tasks and their registry horizons.

    Config keys:
        task_names: tasks to run (mutually exclusive with ``task_groups``)
        task_groups: ``target50`` (default) or any of atomic_seen,
            composite_seen, composite_unseen
        split: scene split, ``pretrain`` (default, as in the OpenPI evaluator)
            or ``target``
        seed: simulator seed (default: 7)
    """

    name = "robocasa"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed = _seed(config, {"task_names", "task_groups", "split"})
        split = config.get("split", "pretrain")
        if split not in ("pretrain", "target"):
            raise ValueError("benchmark.config.split must be pretrain or target")
        catalog = _catalog("robocasa365_target50.jsonl")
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
            episode = {
                "benchmark": self.name,
                "suite": row["suite"],
                "task_name": row["task_name"],
                "horizon": row["horizon"],
                "seed": seed,
                "episode_index": 0,
                "split": split,
            }
            tasks.append(
                BenchmarkTask(
                    task_id=f"robocasa-{row['task_name']}-{split}-seed-{seed}-episode-000",
                    problem=f"Execute RoboCasa task {row['task_name']} with split={split}.",
                    ground_truth=True,
                    metadata={"category": row["suite"], "robotics": episode},
                )
            )
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


BenchmarkRegistry.register("liberopro", LiberoProBenchmark)
BenchmarkRegistry.register("robocasa", RoboCasaBenchmark)
