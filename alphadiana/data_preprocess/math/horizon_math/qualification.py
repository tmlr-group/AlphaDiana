"""Load the reviewed HorizonMath qualification manifest against its pinned catalog."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.math.horizon_math.problem import (
    UPSTREAM_REVISION,
    HorizonMathDataError,
    _load_problem_records,
)

CATALOG_SHA256 = "5dfcf8c3964b2d4050ddf3095d390fdac4edea3d88ac42f99abb07c13cc0e7de"
QUALIFICATION_PATH = Path(__file__).with_name("qualification.json")
COMMON_DEPENDENCIES = [
    "python>=3.12",
    "mpmath>=1.3.0",
    "openai>=2.15.0",
    "google-genai>=1.60.0",
]

_EXPECTED_TASKS = 136
_EXPECTED_MECHANISMS = {
    "numeric_constant": 56,
    "numeric_function": 15,
    "objective": 33,
    "binary": 32,
}
_EVIDENCE_BY_RANGE = {
    "0-39": "README.md#catalog-indices-0-to-39",
    "40-79": "README.md#catalog-indices-40-to-79",
    "80-135": "README.md#catalog-indices-80-to-135",
}
_MATH_STATUSES = frozenset({"open", "known", "unclear"})
_DISPOSITIONS = frozenset({"core", "conditional", "binary_only", "exclude"})
_FEEDBACK_BY_MECHANISM = {
    "numeric_constant": "numeric-only",
    "numeric_function": "numeric-only",
    "objective": "graded",
    "binary": "binary",
}
_ROW_KEYS = frozenset(
    {
        "task_index",
        "task_id",
        "math_status",
        "mechanism",
        "feedback",
        "dependencies",
        "disposition",
        "notes",
        "evidence",
        "source_url",
        "verifier_path",
    }
)
_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "benchmark",
        "source_revision",
        "catalog_sha256",
        "common_dependencies",
        "evidence_sources",
        "tasks",
    }
)


class HorizonMathQualificationError(ValueError):
    """The qualification file does not match the reviewed external catalog."""


def load_qualification(
    upstream_root: Path,
    *,
    qualification_path: Path | None = None,
) -> tuple[dict[str, object], ...]:
    """Return all reviewed rows after validating exact pinned-catalog identity.

    The catalog hash binds indices and task IDs without copying prompts, target
    values, or answers into the qualification manifest. Mathematical status and
    disposition are recorded in the task-level qualification notes. Returned
    dependency lists combine the official CLI's startup requirements with
    each row's task requirements.
    """

    records, catalog_sha256 = _load_problem_records(upstream_root)
    if catalog_sha256 != CATALOG_SHA256:
        raise HorizonMathQualificationError(
            "HorizonMath qualification requires the pinned catalog SHA-256 "
            f"{CATALOG_SHA256}, got {catalog_sha256}"
        )
    if len(records) != _EXPECTED_TASKS:
        raise HorizonMathQualificationError(
            f"pinned HorizonMath catalog must contain {_EXPECTED_TASKS} tasks"
        )

    path = QUALIFICATION_PATH if qualification_path is None else qualification_path
    if not isinstance(path, Path):
        raise TypeError("qualification_path must be a pathlib.Path")
    payload = _load_json_object(path)
    if frozenset(payload) != _TOP_LEVEL_KEYS:
        raise HorizonMathQualificationError(
            "qualification manifest has unexpected top-level fields"
        )
    if payload.get("schema_version") != 1:
        raise HorizonMathQualificationError("unsupported qualification schema_version")
    if payload.get("benchmark") != "horizon_math":
        raise HorizonMathQualificationError("qualification benchmark must be horizon_math")
    if payload.get("source_revision") != UPSTREAM_REVISION:
        raise HorizonMathQualificationError(
            "qualification source_revision does not match the adapter revision"
        )
    if payload.get("catalog_sha256") != catalog_sha256:
        raise HorizonMathQualificationError(
            "qualification catalog_sha256 does not match the external catalog"
        )
    if payload.get("common_dependencies") != COMMON_DEPENDENCIES:
        raise HorizonMathQualificationError(
            "qualification common_dependencies do not match the audited evaluator startup"
        )
    evidence_sources = payload.get("evidence_sources")
    if (
        not isinstance(evidence_sources, dict)
        or evidence_sources.keys() != _EVIDENCE_BY_RANGE.keys()
        or any(not isinstance(ref, str) or not ref.strip() for ref in evidence_sources.values())
    ):
        raise HorizonMathQualificationError("qualification evidence_sources must cite each catalog range")
    if qualification_path is None and evidence_sources != _EVIDENCE_BY_RANGE:
        raise HorizonMathQualificationError("bundled qualification evidence_sources are not canonical")

    tasks = payload.get("tasks")
    if isinstance(tasks, (str, bytes)) or not isinstance(tasks, Sequence):
        raise HorizonMathQualificationError("qualification tasks must be an array")
    if len(tasks) != _EXPECTED_TASKS:
        raise HorizonMathQualificationError(
            f"qualification must contain exactly {_EXPECTED_TASKS} rows"
        )

    root = upstream_root.resolve()
    rows: list[dict[str, object]] = []
    mechanisms: Counter[str] = Counter()
    for index, (value, record) in enumerate(zip(tasks, records, strict=True)):
        row = _validated_row(value, index=index)
        task_id = str(record["id"])
        if row["task_index"] != index or row["task_id"] != task_id:
            raise HorizonMathQualificationError(
                f"qualification row {index} does not match catalog task {task_id!r}"
            )

        expected_mechanism = _catalog_mechanism(record, index=index)
        if row["mechanism"] != expected_mechanism:
            raise HorizonMathQualificationError(
                f"qualification row {index} mechanism does not match the catalog"
            )
        expected_feedback = _FEEDBACK_BY_MECHANISM[expected_mechanism]
        if row["feedback"] != expected_feedback:
            raise HorizonMathQualificationError(
                f"qualification row {index} feedback does not match its mechanism"
            )
        if row["source_url"] != record.get("source_url"):
            raise HorizonMathQualificationError(
                f"qualification row {index} source_url does not match the catalog"
            )

        expected_evidence = evidence_sources[_evidence_range_for_index(index)]
        if row["evidence"] != [expected_evidence]:
            raise HorizonMathQualificationError(
                f"qualification row {index} must cite its declared range evidence"
            )
        expected_verifier = (
            "scripts/evaluator/batch.py"
            if expected_mechanism.startswith("numeric_")
            else f"validators/{task_id}.py"
        )
        if row["verifier_path"] != expected_verifier:
            raise HorizonMathQualificationError(
                f"qualification row {index} verifier_path does not match its evaluator"
            )
        if not (root / expected_verifier).is_file():
            raise HorizonMathQualificationError(
                f"qualification row {index} evaluator is missing: {expected_verifier}"
            )

        row["dependencies"] = list(dict.fromkeys([*COMMON_DEPENDENCIES, *row["dependencies"]]))
        mechanisms[expected_mechanism] += 1
        rows.append(row)

    if dict(mechanisms) != _EXPECTED_MECHANISMS:
        raise HorizonMathQualificationError(
            f"qualification mechanism counts changed: {dict(mechanisms)}"
        )
    if len({row["task_id"] for row in rows}) != _EXPECTED_TASKS:
        raise HorizonMathQualificationError("qualification task IDs must be unique")
    return tuple(rows)


def _load_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_bytes())
    except OSError as exc:
        raise HorizonMathQualificationError(
            f"could not read HorizonMath qualification {path}: {exc}"
        ) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HorizonMathQualificationError(
            f"HorizonMath qualification is not valid UTF-8 JSON: {exc}"
        ) from exc
    if not isinstance(payload, Mapping):
        raise HorizonMathQualificationError("qualification manifest must be an object")
    return dict(payload)


def _validated_row(value: object, *, index: int) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise HorizonMathQualificationError(f"qualification row {index} must be an object")
    row = dict(value)
    if frozenset(row) != _ROW_KEYS:
        raise HorizonMathQualificationError(f"qualification row {index} has unexpected fields")
    task_index = row.get("task_index")
    if isinstance(task_index, bool) or not isinstance(task_index, int):
        raise HorizonMathQualificationError(
            f"qualification row {index} task_index must be an integer"
        )
    for key in ("task_id", "notes", "source_url", "verifier_path"):
        value = row.get(key)
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise HorizonMathQualificationError(
                f"qualification row {index} {key} must be a trimmed non-empty string"
            )
    if row.get("math_status") not in _MATH_STATUSES:
        raise HorizonMathQualificationError(
            f"qualification row {index} has unsupported math_status"
        )
    mechanism = row.get("mechanism")
    if mechanism not in _FEEDBACK_BY_MECHANISM:
        raise HorizonMathQualificationError(f"qualification row {index} has unsupported mechanism")
    if row.get("disposition") not in _DISPOSITIONS:
        raise HorizonMathQualificationError(
            f"qualification row {index} has unsupported disposition"
        )
    _validated_string_list(row.get("dependencies"), index=index, field="dependencies")
    _validated_string_list(row.get("evidence"), index=index, field="evidence")
    return row


def _validated_string_list(value: object, *, index: int, field: str) -> None:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or not value:
        raise HorizonMathQualificationError(
            f"qualification row {index} {field} must be a non-empty array"
        )
    if any(not isinstance(item, str) or not item.strip() or item != item.strip() for item in value):
        raise HorizonMathQualificationError(
            f"qualification row {index} {field} entries must be trimmed strings"
        )
    if len(set(value)) != len(value):
        raise HorizonMathQualificationError(
            f"qualification row {index} {field} entries must be unique"
        )


def _catalog_mechanism(record: Mapping[str, Any], *, index: int) -> str:
    mode = record["evaluation_mode"]
    output_type = record["output_type"]
    if mode == "ground_truth_computable":
        if output_type == "constant":
            return "numeric_constant"
        if output_type == "function":
            return "numeric_function"
        raise HorizonMathDataError(
            f"problems_full.json[{index}] has unsupported numeric output_type {output_type!r}"
        )
    if mode == "benchmark_best_known":
        return "objective"
    if mode == "new_construction":
        return "binary"
    raise HorizonMathDataError(
        f"problems_full.json[{index}] has unsupported evaluation_mode {mode!r}"
    )


def _evidence_range_for_index(index: int) -> str:
    if index < 40:
        return "0-39"
    if index < 80:
        return "40-79"
    return "80-135"


__all__ = [
    "CATALOG_SHA256",
    "COMMON_DEPENDENCIES",
    "HorizonMathQualificationError",
    "QUALIFICATION_PATH",
    "load_qualification",
]
