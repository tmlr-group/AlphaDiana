"""Select native robotics tasks without importing a simulator or policy runtime."""

from __future__ import annotations

import json
from copy import deepcopy
from importlib.resources import files

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark

LIBEROPRO_SUITES = tuple(
    f"{base}_{perturbation}"
    for base in ("libero_goal", "libero_spatial", "libero_10", "libero_object")
    for perturbation in ("object", "swap", "lan", "task")
)
LIBEROPRO_HORIZONS = {
    "libero_goal": 300,
    "libero_spatial": 220,
    "libero_10": 520,
    "libero_object": 280,
}
ROBOCASA_TASK_GROUPS = ("atomic_seen", "composite_seen", "composite_unseen")
_EPISODE_FIELDS = {"seed", "episode_index"}


def _episode_config(config: dict, selection_fields: set[str]) -> int:
    """Validate the first-episode settings and return the simulator seed."""
    if not isinstance(config, dict):
        raise ValueError("benchmark.config must be a mapping")
    unknown = set(config) - selection_fields - _EPISODE_FIELDS
    if unknown:
        raise ValueError(f"Unsupported benchmark.config fields: {sorted(unknown)}")
    seed = config.get("seed", 7)
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("benchmark.config.seed must be an integer in [0, 2**32)")
    episode = config.get("episode_index", 0)
    if type(episode) is not int or episode != 0:
        raise ValueError(
            "benchmark.config.episode_index must be 0; this adapter only supports "
            "the first episode of a fresh task stream"
        )
    return seed


def _selection(config: dict, key: str, allowed: tuple, value_type: type) -> list:
    values = config.get(key, list(allowed))
    if not isinstance(values, list) or not values:
        raise ValueError(f"benchmark.config.{key} must be a nonempty list")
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
    source = files(__package__).joinpath(name)
    return [
        json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()
    ]


@register_benchmark("liberopro")
class LiberoProBenchmark(Benchmark):
    """The 160 task identities in LIBERO-Pro's 16 published perturbation cells."""

    name = "liberopro"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed = _episode_config(config, {"suites", "task_indices"})
        suites = _selection(config, "suites", LIBEROPRO_SUITES, str)
        indices = _selection(config, "task_indices", tuple(range(10)), int)
        tasks: list[BenchmarkTask] = []
        for row in _catalog("liberopro_task_catalog.jsonl"):
            if row["suite"] not in suites or row["task_index"] not in indices:
                continue
            base, perturbation = row["suite"].rsplit("_", 1)
            identity = {
                "benchmark": self.name,
                **row,
                "horizon": LIBEROPRO_HORIZONS[base],
                "seed": seed,
                "episode_index": 0,
                "category": perturbation,
            }
            tasks.append(
                BenchmarkTask(
                    task_id=(
                        f"liberopro-{row['suite']}-task-{row['task_index']:03d}"
                        f"-seed-{seed}-episode-000"
                    ),
                    # Perturbed BDDL language can disagree with the filename.
                    # The worker obtains the actual policy prompt at reset.
                    problem=(
                        f"Execute LIBERO-Pro task {row['task_name']} "
                        f"in suite {row['suite']}."
                    ),
                    ground_truth=True,
                    metadata={
                        "robotics": identity,
                        "benchmark_config": deepcopy(config),
                    },
                )
            )
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"


@register_benchmark("robocasa")
class RoboCasaBenchmark(Benchmark):
    """The official RoboCasa365 target50 task identities and registry horizons."""

    name = "robocasa"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        seed = _episode_config(config, {"task_names", "task_groups", "split"})
        if "task_names" in config and "task_groups" in config:
            raise ValueError("Provide task_names or task_groups, not both")
        split = config.get("split", "pretrain")
        if split not in ("pretrain", "target"):
            raise ValueError("benchmark.config.split must be pretrain or target")
        catalog = _catalog("robocasa365_target50.jsonl")
        names = None
        if "task_names" in config:
            names = _selection(
                config, "task_names", tuple(row["task_name"] for row in catalog), str
            )
            groups = ROBOCASA_TASK_GROUPS
        else:
            groups = _selection(
                {"task_groups": config.get("task_groups", ["target50"])},
                "task_groups",
                ("target50", *ROBOCASA_TASK_GROUPS),
                str,
            )
            if "target50" in groups:
                if len(groups) != 1:
                    raise ValueError(
                        "task_groups target50 overlaps every other task group"
                    )
                groups = ROBOCASA_TASK_GROUPS
        tasks: list[BenchmarkTask] = []
        for row in catalog:
            if row["suite"] not in groups or (
                names is not None and row["task_name"] not in names
            ):
                continue
            identity = {
                "benchmark": self.name,
                "suite": row["suite"],
                "task_name": row["task_name"],
                "horizon": row["horizon"],
                "seed": seed,
                "episode_index": 0,
                "split": split,
                "category": row["suite"],
            }
            tasks.append(
                BenchmarkTask(
                    task_id=f"robocasa-{row['task_name']}-{split}-seed-{seed}-episode-000",
                    problem=f"Execute RoboCasa task {row['task_name']} with split={split}.",
                    ground_truth=True,
                    metadata={
                        "robotics": identity,
                        "benchmark_config": deepcopy(config),
                    },
                )
            )
        return tasks

    def default_scorer(self) -> str:
        return "native_episode"
