"""Build a protected HLE measurement bundle from frozen JSONL exports."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path

from alphadiana.benchmarks.base import BenchmarkTask

from .dataset import build_hle_evaluation_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument(
        "--solver-record",
        required=True,
        action="append",
        metavar="SOURCE=PATH",
        help="repeat for OpenCode, ZeroClaw, and any separately reported supplement",
    )
    parser.add_argument("--calibration-ids", required=True, type=Path)
    parser.add_argument("--holdout-ids", required=True, type=Path)
    parser.add_argument("--dataset-revision", required=True)
    parser.add_argument("--dataset-path", default="skylenage/HLE-Verified")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    tasks = tuple(_task(row) for row in _read_jsonl(args.tasks))
    records: list[dict[str, object]] = []
    for value in args.solver_record:
        source, separator, raw_path = value.partition("=")
        if not separator or not source.strip() or not raw_path.strip():
            parser.error("--solver-record must use SOURCE=PATH")
        for row in _read_solver_records(Path(raw_path)):
            prepared = dict(row)
            if "solver_source" in prepared and prepared["solver_source"] != source.strip():
                raise ValueError("solver record source conflicts with --solver-record source")
            prepared["solver_source"] = source.strip()
            records.append(prepared)
    dataset = build_hle_evaluation_dataset(
        tasks,
        records,
        dataset_revision=args.dataset_revision,
        calibration_item_ids=_read_ids(args.calibration_ids),
        holdout_item_ids=_read_ids(args.holdout_ids),
        dataset_path=args.dataset_path,
    )
    dataset.write(args.output)
    print(
        json.dumps(
            {
                "manifest_digest": dataset.manifest.digest,
                "calibration_samples": len(dataset.calibration_requests),
                "holdout_samples": len(dataset.holdout_requests),
                "dropped_outside_hle": dataset.dropped_outside_hle,
            },
            sort_keys=True,
        )
    )
    return 0


def _read_jsonl(path: Path) -> list[Mapping[str, object]]:
    rows: list[Mapping[str, object]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, Mapping):
            raise ValueError(f"{path}:{number} must contain a JSON object")
        rows.append(value)
    return rows


def _read_solver_records(path: Path) -> list[Mapping[str, object]]:
    """Read Diana JSONL or a native result store containing ``tasks/*.json``."""

    if path.is_dir():
        task_dir = path / "tasks" if (path / "tasks").is_dir() else path
        files = sorted(task_dir.glob("*.json"))
        if not files:
            raise ValueError(f"{path} contains no task JSON records")
        rows = []
        for file in files:
            rows.extend(_read_solver_records(file))
        return rows
    if path.suffix == ".jsonl":
        return _read_jsonl(path)
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, list) and all(isinstance(row, Mapping) for row in value):
        return value
    raise ValueError(f"{path} must contain a JSON object or array of objects")


def _task(row: Mapping[str, object]) -> BenchmarkTask:
    expected = {"task_id", "problem", "ground_truth", "metadata"}
    if set(row) != expected or not isinstance(row["metadata"], dict):
        raise ValueError("task rows must contain task_id, problem, ground_truth and metadata")
    if not isinstance(row["task_id"], str) or not row["task_id"].strip():
        raise ValueError("task_id must be non-empty text")
    if not isinstance(row["problem"], str) or not row["problem"].strip():
        raise ValueError("problem must be non-empty text")
    return BenchmarkTask(
        task_id=row["task_id"],
        problem=row["problem"],
        ground_truth=row["ground_truth"],
        metadata=dict(row["metadata"]),
    )


def _read_ids(path: Path) -> tuple[str, ...]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{path} must contain a JSON array of item IDs")
    return tuple(value)


if __name__ == "__main__":
    raise SystemExit(main())
