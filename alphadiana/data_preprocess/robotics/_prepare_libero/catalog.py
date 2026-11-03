"""Verified task catalogs for harness-backed LIBERO benchmarks."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.robotics.protocols.libero import (
    LIBERO_REVISION,
    LIBERO_SUITES,
    LIBEROPRO_ASSET_REVISION,
    LIBEROPRO_REVISION,
    LIBEROPRO_SUITES,
)
from alphadiana.data_preprocess.robotics.sources import VERSIONS

SNAPSHOT_PROTOCOL_VERSION = 1
SNAPSHOT_DIRECTORY = Path(__file__).resolve().parents[1] / "snapshots"
LIBERO_SNAPSHOT_PATH = SNAPSHOT_DIRECTORY / "libero_task_catalog.jsonl"
LIBEROPRO_SNAPSHOT_PATH = SNAPSHOT_DIRECTORY / "liberopro_task_catalog.jsonl"

_LIBERO_REQUIRED_FIELDS = frozenset(
    {
        "source_record_id",
        "suite",
        "task_order_index",
        "task_index",
        "task_name",
        "language",
        "problem_folder",
        "bddl_file",
        "init_states_file",
        "initial_state_count",
    }
)
_LIBERO_OPTIONAL_FIELDS = frozenset({"problem"})
_LIBEROPRO_FIELDS = frozenset({"suite", "task_index", "task_name"})


def _pins(benchmark: str) -> dict[str, str]:
    pins = {"vla-evaluation-harness": VERSIONS["vla-evaluation-harness"]}
    if benchmark == "libero":
        return {**pins, "libero": LIBERO_REVISION}
    if benchmark == "liberopro":
        return {
            **pins,
            "liberopro": LIBEROPRO_REVISION,
            "liberopro-assets": LIBEROPRO_ASSET_REVISION,
        }
    raise ValueError(f"unsupported LIBERO catalog benchmark {benchmark!r}")


def _nonempty(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"LIBERO catalog {field} must be a canonical non-empty string")
    return value


def _index(value: object, *, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"LIBERO catalog {field} must be a non-negative integer")
    return value


def validate_libero_rows(rows: Sequence[Mapping[str, Any]]) -> None:
    expected_counts = {suite: 90 if suite == "libero_90" else 10 for suite in LIBERO_SUITES}
    grouped = {suite: [] for suite in LIBERO_SUITES}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("LIBERO catalog rows must be JSON objects")
        fields = frozenset(row)
        if (
            not _LIBERO_REQUIRED_FIELDS <= fields
            or not (fields - _LIBERO_REQUIRED_FIELDS) <= _LIBERO_OPTIONAL_FIELDS
        ):
            raise ValueError("LIBERO catalog row has unsupported or missing fields")
        suite = _nonempty(row.get("suite"), field="suite")
        if suite not in grouped:
            raise ValueError(f"LIBERO catalog has unknown suite {suite!r}")
        if _index(row.get("task_order_index"), field="task_order_index") != 0:
            raise ValueError("LIBERO harness catalog supports only task_order_index=0")
        task_index = _index(row.get("task_index"), field="task_index")
        for field in (
            "source_record_id",
            "task_name",
            "language",
            "problem_folder",
            "bddl_file",
            "init_states_file",
        ):
            _nonempty(row.get(field), field=field)
        if "problem" in row:
            _nonempty(row["problem"], field="problem")
        if _index(row.get("initial_state_count"), field="initial_state_count") < 50:
            raise ValueError("LIBERO catalog tasks require at least 50 initial states")
        grouped[suite].append(task_index)
    for suite, expected_count in expected_counts.items():
        if grouped[suite] != list(range(expected_count)):
            raise ValueError(
                f"LIBERO catalog suite {suite!r} must contain ordered task indexes "
                f"0..{expected_count - 1}"
            )


def validate_liberopro_rows(rows: Sequence[Mapping[str, Any]]) -> None:
    grouped = {suite: [] for suite in LIBEROPRO_SUITES}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("LIBERO-Pro catalog rows must be JSON objects")
        if frozenset(row) != _LIBEROPRO_FIELDS:
            raise ValueError("LIBERO-Pro catalog row has unsupported or missing fields")
        suite = _nonempty(row.get("suite"), field="suite")
        if suite not in grouped:
            raise ValueError(f"LIBERO-Pro catalog has unknown suite {suite!r}")
        grouped[suite].append(_index(row.get("task_index"), field="task_index"))
        _nonempty(row.get("task_name"), field="task_name")
    for suite, indexes in grouped.items():
        if indexes != list(range(10)):
            raise ValueError(
                f"LIBERO-Pro catalog suite {suite!r} must contain ordered task indexes 0..9"
            )


def _read(path: Path, *, benchmark: str) -> tuple[list[dict[str, Any]], str]:
    try:
        content = path.read_bytes()
        metadata = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        rows = [json.loads(line) for line in content.splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read packaged {benchmark} task catalog {path}: {exc}") from exc
    protocol = {
        "name": "harness_task_catalog",
        "version": SNAPSHOT_PROTOCOL_VERSION,
        "benchmark": benchmark,
    }
    if not isinstance(metadata, dict) or metadata.get("protocol") != protocol:
        raise ValueError(f"packaged {benchmark} task catalog has an unsupported protocol")
    if metadata.get("upstream_pins") != _pins(benchmark):
        raise ValueError(f"packaged {benchmark} task catalog pins disagree with runtime pins")
    digest = hashlib.sha256(content).hexdigest()
    if metadata.get("sha256") != digest:
        raise ValueError(f"packaged {benchmark} task catalog digest mismatch")
    if metadata.get("row_count") != len(rows):
        raise ValueError(f"packaged {benchmark} task catalog row count mismatch")
    return rows, digest


def libero_rows(
    suite: str,
    path: Path = LIBERO_SNAPSHOT_PATH,
) -> tuple[list[dict[str, Any]], str]:
    rows, digest = _read(path, benchmark="libero")
    validate_libero_rows(rows)
    selected = [row for row in rows if row["suite"] == suite]
    if not selected:
        raise ValueError(f"packaged LIBERO task catalog has no suite {suite!r}")
    return selected, digest


def liberopro_task_names(
    suite: str,
    path: Path = LIBEROPRO_SNAPSHOT_PATH,
) -> tuple[tuple[str, ...], str]:
    rows, digest = _read(path, benchmark="liberopro")
    validate_liberopro_rows(rows)
    names = tuple(row["task_name"] for row in rows if row["suite"] == suite)
    if not names:
        raise ValueError(f"packaged LIBERO-Pro task catalog has no suite {suite!r}")
    return names, digest


def write_catalog(path: Path, *, benchmark: str, rows: Sequence[Mapping[str, Any]]) -> None:
    materialized = [dict(row) for row in rows]
    if benchmark == "libero":
        validate_libero_rows(materialized)
    elif benchmark == "liberopro":
        validate_liberopro_rows(materialized)
    else:
        raise ValueError(f"unsupported LIBERO catalog benchmark {benchmark!r}")
    content = "".join(json.dumps(row, sort_keys=True) + "\n" for row in materialized).encode()
    metadata = {
        "protocol": {
            "name": "harness_task_catalog",
            "version": SNAPSHOT_PROTOCOL_VERSION,
            "benchmark": benchmark,
        },
        "upstream_pins": _pins(benchmark),
        "sha256": hashlib.sha256(content).hexdigest(),
        "row_count": len(materialized),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.with_suffix(".meta.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
