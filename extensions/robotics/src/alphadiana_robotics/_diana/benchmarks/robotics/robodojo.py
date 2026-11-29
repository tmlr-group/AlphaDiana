"""Prepared RoboDojo admission and explicit native task-stream catalogs.

Preparation owns source/layout manifests; Apollo owns native execution. Loading
this module imports neither a simulator nor the optional preparation packages.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from .base import RoboticsBenchmark

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark


def fresh_case_catalog(protocol):
    """The protocol module whose every case runs as one fresh episode, if any."""
    from alphadiana.data_preprocess.robotics.protocols import (
        robodojo_fast5x50,
        robodojo_fast10,
    )

    return {
        robodojo_fast10.PROTOCOL: robodojo_fast10,
        robodojo_fast5x50.PROTOCOL: robodojo_fast5x50,
    }.get(protocol)


def _prepared_panel_id(config) -> str | None:
    """The prepared panel's protocol, or None when load_tasks will report why not."""
    if not isinstance(config, dict) or set(config) & {
        "panel",
        "task_names",
        "episodes",
        "seed",
    }:
        return None
    from alphadiana.data_preprocess.io import dataset_dir, open_dataset

    try:
        prepared = open_dataset(
            dataset_dir(
                config.get("dataset_name", "robodojo_panel60"),
                config.get("dataset_version", "v1"),
                root=config.get("root"),
            )
        )
        panel = json.loads((prepared.root / "private/robodojo_panel.json").read_text())
    except (OSError, TypeError, ValueError):
        return None
    return panel.get("panel_id") if isinstance(panel, dict) else None


_ROBODOJO_CASE_FIELDS = frozenset(
    {
        "case_id",
        "task",
        "runtime_task",
        "variant",
        "replica_id",
        "rollout_index",
        "eval_seed",
        "layout_id",
        "reset_seed",
        "simulator_initial_seed",
        "policy_rng_seed",
        "layout",
        "native_support_trajectories",
    }
)
_ROBODOJO_CASE_INT_FIELDS = (
    "replica_id",
    "rollout_index",
    "eval_seed",
    "layout_id",
    "reset_seed",
    "simulator_initial_seed",
    "policy_rng_seed",
)
_ROBODOJO_EPISODE_KEYS = (
    "benchmark",
    "suite",
    "task_index",
    "task_name",
    "native_task",
    "source_revision",
    "environment_version",
    "protocol",
    "panel_sha256",
    "case",
    "horizon",
)
_PREPARED_CONFIG_KEYS = frozenset(
    {"dataset_name", "dataset_version", "root", "task_indices", "case_ids"}
)
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _validate_robodojo_case(case: dict, *, protocol: str | None, fresh: bool) -> None:
    """Validate one RoboDojo native case record and its hashed asset paths."""
    from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10

    if set(case) != _ROBODOJO_CASE_FIELDS:
        raise ValueError("RoboDojo case fields differ from the native panel schema")
    for key in _ROBODOJO_CASE_INT_FIELDS:
        if type(case[key]) is not int:
            raise ValueError(f"Invalid RoboDojo case {key}")
    if protocol == robodojo_fast10.PROTOCOL:
        # Each Fast case is its own fresh episode at its exact frozen layout.
        if case["rollout_index"] != case["layout_id"]:
            raise ValueError("Fast RoboDojo case must select its own layout slot")
    elif not fresh and (case["rollout_index"] != 0 or case["layout_id"] != 0):
        raise ValueError("Diana RoboDojo requires a fresh layout-zero task stream")
    support = case["native_support_trajectories"]
    if not isinstance(support, list):
        raise ValueError("RoboDojo support trajectories must be a list")
    for record in [case["layout"], *support]:
        if not isinstance(record, dict) or set(record) != {"path", "sha256"}:
            raise ValueError("RoboDojo native assets require path and SHA-256")
        path, digest = record["path"], record["sha256"]
        if (
            not isinstance(path, str)
            or not path
            or PurePosixPath(path).is_absolute()
            or ".." in PurePosixPath(path).parts
            or not isinstance(digest, str)
            or _SHA256_RE.fullmatch(digest) is None
        ):
            raise ValueError("Invalid RoboDojo native asset identity")


def expected_robodojo_episode(raw: dict) -> dict:
    """Validate the fresh-episode contract and project only execution inputs."""
    from alphacore.environments.robotics.schemas import RobotTask

    from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
        PROTOCOL,
        validate_robodojo_task,
    )

    task = RobotTask(
        task_id="diana-robodojo-admission",
        benchmark=raw.get("benchmark"),
        instruction=raw.get("task_name"),
        environment_version=raw.get("environment_version"),
        backend_metadata=raw,
    )
    validate_robodojo_task(task)
    protocol = raw.get("protocol")
    fresh = fresh_case_catalog(protocol) is not None
    if protocol != PROTOCOL and not fresh:
        raise ValueError(
            "Diana RoboDojo requires the standard prepared panel or a Fast catalog"
        )
    for key, expected in (("episode_index", 0), ("episode_count", 1)):
        if type(raw.get(key)) is not int or raw[key] != expected:
            raise ValueError("Diana RoboDojo requires one fresh episode per task")
    if (
        type(raw.get("horizon")) is not int
        or raw["horizon"] != raw["max_episode_steps"]
    ):
        raise ValueError(
            "Diana RoboDojo horizon differs from the prepared native limit"
        )
    _validate_robodojo_case(raw["case"], protocol=protocol, fresh=fresh)
    return {key: raw[key] for key in _ROBODOJO_EPISODE_KEYS} | {
        "extra_episode_steps": raw.get("extra_episode_steps", 0)
    }


def _parse_prepared_config(config: dict) -> tuple[str, str, str | None, list[int]]:
    """Validate prepared-dataset RoboDojo benchmark options before opening files."""
    from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
        TASK_HORIZONS,
    )

    unknown = set(config) - _PREPARED_CONFIG_KEYS
    if unknown:
        raise ValueError(
            f"Unsupported RoboDojo benchmark.config fields: {sorted(unknown)}"
        )
    indices = config.get("task_indices", list(range(len(TASK_HORIZONS))))
    if (
        not isinstance(indices, list)
        or not indices
        or any(type(i) is not int or not 0 <= i < len(TASK_HORIZONS) for i in indices)
        or len(set(indices)) != len(indices)
    ):
        raise ValueError("RoboDojo task_indices must be distinct integers in 0..9")
    name, version = (
        config.get("dataset_name", "robodojo_panel60"),
        config.get("dataset_version", "v1"),
    )
    if any(not isinstance(v, str) or not v for v in (name, version)):
        raise ValueError(
            "RoboDojo dataset_name and dataset_version must be nonempty strings"
        )
    root = config.get("root")
    if root is not None and (not isinstance(root, str) or not root):
        raise ValueError("RoboDojo root must be a nonempty path string")
    return name, version, root, indices


def _load_verified_panel(
    name: str, version: str, root: str | None, config: dict
) -> tuple[dict, object | None, list[dict], list[str] | None, dict[str, dict]]:
    """Load and verify the frozen native panel sidecar against its catalog."""
    from alphadiana.data_preprocess.io import (
        dataset_dir,
        open_dataset,
        read_manifest,
    )
    from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
        PROTOCOL,
        ROBODOJO_REVISION,
    )
    from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import (
        REVISION,
        SCHEMA,
        canonical_sha256,
        case_specs,
    )

    prepared = open_dataset(dataset_dir(name, version, root=root))
    manifest = read_manifest(prepared.manifest_path)
    if (
        manifest.builder_name != "robodojo"
        or manifest.source_revision != ROBODOJO_REVISION
    ):
        raise ValueError("RoboDojo requires its pinned prepared dataset")
    panel = json.loads((prepared.root / "private/robodojo_panel.json").read_text())
    if (
        not isinstance(panel, dict)
        or panel.get("schema") != SCHEMA
        or (
            panel.get("panel_id") != PROTOCOL
            and fresh_case_catalog(panel.get("panel_id")) is None
        )
        or panel.get("native_source_commit") != ROBODOJO_REVISION
        or panel.get("harness_revision") != REVISION
        or panel.get("panel_sha256")
        != canonical_sha256({k: v for k, v in panel.items() if k != "panel_sha256"})
    ):
        raise ValueError(
            "RoboDojo native panel identity differs from its frozen content"
        )
    # A Fast catalog runs every case as one fresh episode; Panel60 keeps
    # its layout-zero task streams.
    catalog = fresh_case_catalog(panel["panel_id"])
    fast = catalog is not None
    if fast and "task_indices" in config:
        raise ValueError("Select Fast cases by case_ids, not task_indices")
    specs = list(
        catalog.case_specs(panel.get("eval_seed"))
        if fast
        else case_specs(panel.get("eval_seed"))
    )
    selected = config.get("case_ids")
    if selected is not None and (
        not fast
        or not isinstance(selected, list)
        or not selected
        or len(set(selected)) != len(selected)
        or not set(selected) <= {c["case_id"] for c in specs}
    ):
        raise ValueError("case_ids must be distinct Fast case IDs")
    cases = panel.get("cases")
    if not isinstance(cases, list) or len(cases) != len(specs):
        raise ValueError("RoboDojo native panel must contain all prepared cases")
    for case, spec in zip(cases, specs):
        if not isinstance(case, dict) or any(
            type(case.get(k)) is not type(v) or case[k] != v for k, v in spec.items()
        ):
            raise ValueError("RoboDojo native panel case differs from its catalog")
    return panel, catalog, specs, selected, {c["case_id"]: c for c in cases}


def _task_from_prepared_row(
    row,
    *,
    panel: dict,
    by_id: dict[str, dict],
    seen: set[str],
    fast: bool,
    selected: list[str] | None,
    indices: list[int],
) -> BenchmarkTask | None:
    """Validate one prepared RoboDojo row and convert it to a BenchmarkTask if selected."""
    from alphacore.environments.robotics.schemas import RobotTask

    from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
        ROBODOJO_REVISION,
        validate_robodojo_task,
    )

    payload = row.env_payload
    case = payload.get("case", {})
    case_id = case.get("case_id") if isinstance(case, dict) else None
    if case_id not in by_id or case_id in seen or case != by_id[case_id]:
        raise ValueError("RoboDojo prepared case differs from its frozen panel")
    seen.add(case_id)
    if payload.get("panel_sha256") != panel["panel_sha256"]:
        raise ValueError("RoboDojo prepared row differs from its native panel digest")
    if (
        type(payload.get("initial_state_index")) is not int
        or payload["initial_state_index"] != case["rollout_index"]
        or row.source_revision != ROBODOJO_REVISION
        or row.statement != payload.get("task_name")
    ):
        raise ValueError("RoboDojo prepared row source/task/layout identity changed")
    validate_robodojo_task(
        RobotTask(
            task_id=row.task_uid,
            benchmark=payload.get("benchmark"),
            instruction=row.statement,
            environment_version=payload.get("environment_version"),
            backend_metadata=payload,
        )
    )
    if case["rollout_index"] != 0 and not fast:
        return None
    stream = {
        **payload,
        "horizon": payload.get("max_episode_steps"),
        "episode_index": 0,
        "episode_count": 1,
    }
    expected_robodojo_episode(stream)
    keep = (
        selected is None or case["case_id"] in selected
        if fast
        else payload["task_index"] in indices
    )
    if not keep:
        return None
    return BenchmarkTask(
        task_id=row.task_uid,
        problem=row.statement,
        ground_truth=True,
        metadata={"category": "robodojo", "robotics": stream},
    )


@register_benchmark("robodojo")
class RoboDojoBenchmark(RoboticsBenchmark):
    """Keep prepared layout-zero defaults and accept explicit native stream selection.

    Config: dataset_name (robodojo_panel60), dataset_version (v1), root (the
    preparation output root), task_indices (0..9, defaults to all ten).
    A separate prepared dataset selects each native evaluation group 0/1/2.
    A prepared Fast dataset (robodojo_fast10_v1, or the diagnostic
    robodojo_fast5x50_officialloop_v1) yields each of its cases as one fresh
    episode; ``case_ids`` optionally selects some.
    ``panel``, ``task_names``, ``episodes`` or ``seed`` select the native
    Panel60/Memory60 or explicit ``panel="official"`` stream catalog. That route
    explicitly uses native_episode;
    the existing prepared route keeps its paired Apollo scorer default.
    """

    name = "robodojo"

    @classmethod
    def validate_experiment_config(cls, config) -> list[str]:
        from alphadiana.data_preprocess.robotics.protocols import robodojo_fast5x50

        errors = super().validate_experiment_config(config)
        # Each official-loop rollout starts at its predecessor's verified native
        # layout, so a stream cannot run two rollouts at once.
        if (
            config.max_concurrent != 1
            and _prepared_panel_id(config.benchmark_config)
            == robodojo_fast5x50.PROTOCOL
        ):
            errors.append(
                f"{robodojo_fast5x50.PROTOCOL} runs each stream in catalog order "
                "and requires max_concurrent=1"
            )
        return errors

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        if not isinstance(config, dict):
            raise ValueError("benchmark.config must be a mapping")
        if set(config) & {"panel", "task_names", "episodes", "seed"}:
            from alphadiana.benchmarks.robotics.benchmark import robodojo_panel_tasks

            return robodojo_panel_tasks(config)
        from alphadiana.data_preprocess import read_prepared
        from alphadiana.data_preprocess.robotics.protocols import robodojo_fast5x50

        name, version, root, indices = _parse_prepared_config(config)
        panel, catalog, specs, selected, by_id = _load_verified_panel(
            name, version, root, config
        )
        fast = catalog is not None
        rows = read_prepared(name, version, root, split="test")
        if len(rows) != len(specs) or len({r.task_uid for r in rows}) != len(specs):
            raise ValueError("RoboDojo requires all distinct prepared rows")
        seen, tasks = set(), []
        for row in rows:
            task = _task_from_prepared_row(
                row,
                panel=panel,
                by_id=by_id,
                seen=seen,
                fast=fast,
                selected=selected,
                indices=indices,
            )
            if task is not None:
                tasks.append(task)
        if catalog is robodojo_fast5x50:
            order = {case["case_id"]: index for index, case in enumerate(specs)}
            tasks.sort(
                key=lambda task: order[task.metadata["robotics"]["case"]["case_id"]]
            )
        wanted = len(selected or specs) if fast else len(indices)
        if len(tasks) != wanted:
            raise ValueError("RoboDojo prepared dataset is missing selected tasks")
        return tasks

    def default_scorer(self) -> str:
        return "apollo_robotics_episode"
