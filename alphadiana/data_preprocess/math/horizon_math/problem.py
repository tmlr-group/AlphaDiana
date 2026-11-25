"""Load the public HorizonMath catalog into public Math task data."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.math.task import MathTask

UPSTREAM_REPOSITORY = "https://github.com/ewang26/HorizonMath"
UPSTREAM_REVISION = "a138d4fa960027203efd010824f8cbc53f2396d4"

_EVALUATION_MODES = frozenset(
    {
        "ground_truth_computable",
        "benchmark_best_known",
        "new_construction",
    }
)


class HorizonMathDataError(ValueError):
    """The supplied HorizonMath checkout does not satisfy the adapter contract."""


def load_tasks(upstream_root: Path) -> tuple[MathTask, ...]:
    """Project the official public catalog onto independent Math task records.

    Numeric ground truth, test-point answers, baselines, and validator internals
    deliberately stay in the upstream checkout. Only task identity and
    prompt-safe taxonomy cross into ``MathTask.metadata``; the Verifier
    owns dataset provenance once for the whole catalog.
    """

    records, _ = _load_problem_records(upstream_root)
    return tuple(
        MathTask(
            input_id=record["id"],
            problem=record["prompt"],
            metadata=_task_metadata(record),
        )
        for record in records
    )


def _load_problem_records(upstream_root: Path) -> tuple[tuple[dict[str, Any], ...], str]:
    root = _require_upstream_root(upstream_root)
    catalog_path = root / "data" / "problems_full.json"
    try:
        raw_bytes = catalog_path.read_bytes()
    except OSError as exc:
        raise HorizonMathDataError(
            f"could not read HorizonMath catalog {catalog_path}: {exc}"
        ) from exc
    try:
        payload = json.loads(raw_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HorizonMathDataError(
            f"HorizonMath catalog {catalog_path} is not valid UTF-8 JSON: {exc}"
        ) from exc
    if not isinstance(payload, list) or not payload:
        raise HorizonMathDataError("HorizonMath problems_full.json must be a non-empty array")

    records: list[dict[str, Any]] = []
    identifiers: set[str] = set()
    for index, value in enumerate(payload):
        record = _validated_record(value, index=index)
        task_id = record["id"]
        if task_id in identifiers:
            raise HorizonMathDataError(f"duplicate HorizonMath problem id {task_id!r}")
        identifiers.add(task_id)
        records.append(record)

    return tuple(records), hashlib.sha256(raw_bytes).hexdigest()


def _require_upstream_root(value: Path) -> Path:
    if not isinstance(value, Path):
        raise TypeError("upstream_root must be a pathlib.Path")
    root = value.resolve()
    if not root.is_dir():
        raise HorizonMathDataError(f"HorizonMath upstream root does not exist: {root}")
    return root


def _validated_record(value: object, *, index: int) -> dict[str, Any]:
    where = f"problems_full.json[{index}]"
    if not isinstance(value, Mapping):
        raise HorizonMathDataError(f"{where} must be an object")
    record = dict(value)
    for name in ("id", "domain", "output_type", "evaluation_mode"):
        field = record.get(name)
        if not isinstance(field, str) or not field.strip():
            raise HorizonMathDataError(f"{where}.{name} must be a non-empty string")
        record[name] = field.strip()
    prompt = record.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise HorizonMathDataError(f"{where}.prompt must be a non-empty string")

    mode = record["evaluation_mode"]
    if mode not in _EVALUATION_MODES:
        raise HorizonMathDataError(f"{where}.evaluation_mode is unsupported: {mode!r}")
    solvability = record.get("solvability")
    if isinstance(solvability, bool) or not isinstance(solvability, int):
        raise HorizonMathDataError(f"{where}.solvability must be an integer")
    if solvability not in {0, 1, 2, 3}:
        raise HorizonMathDataError(f"{where}.solvability must be in [0, 3]")

    source_url = record.get("source_url")
    if source_url is not None and (not isinstance(source_url, str) or not source_url.strip()):
        raise HorizonMathDataError(f"{where}.source_url must be a non-empty string when present")
    if isinstance(source_url, str):
        record["source_url"] = source_url.strip()
    return record


def _required_file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise HorizonMathDataError(
            f"could not read required HorizonMath file {path}: {exc}"
        ) from exc


def _task_metadata(record: Mapping[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "benchmark": "horizon_math",
        "task_id": record["id"],
        "domain": record["domain"],
        "output_type": record["output_type"],
        "evaluation_mode": record["evaluation_mode"],
        "solvability": record["solvability"],
    }
    source_url = record.get("source_url")
    if source_url is not None:
        metadata["source_url"] = source_url
    return metadata


__all__ = [
    "HorizonMathDataError",
    "UPSTREAM_REPOSITORY",
    "UPSTREAM_REVISION",
    "load_tasks",
]
