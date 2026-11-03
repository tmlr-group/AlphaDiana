"""File-oriented measurement provider operations without command parsers."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from alphadiana.benchmarks.base import BenchmarkTask
from .dataset import HLEEvaluationDataset, build_hle_evaluation_dataset

MEASUREMENT_COMMAND_API_VERSION = 1


def build_dataset_from_files(
    *, tasks: Path, solver_records: Sequence[tuple[str, Path]],
    calibration_ids: Path, holdout_ids: Path, dataset_revision: str, output: Path,
    dataset_path: str = "skylenage/HLE-Verified",
) -> HLEEvaluationDataset:
    """Build and persist a protected bundle using explicit solver source labels."""
    task_rows = tuple(_task(row) for row in read_jsonl(tasks))
    records: list[dict[str, object]] = []
    for source, path in solver_records:
        if not isinstance(source, str) or not source.strip():
            raise ValueError("solver record source must be non-empty text")
        source = source.strip()
        for row in read_solver_records(path):
            prepared = dict(row)
            if "solver_source" in prepared and prepared["solver_source"] != source:
                raise ValueError("solver record source conflicts with --solver-record source")
            prepared["solver_source"] = source
            records.append(prepared)
    dataset = build_hle_evaluation_dataset(
        task_rows, records, dataset_revision=dataset_revision,
        calibration_item_ids=_read_ids(calibration_ids),
        holdout_item_ids=_read_ids(holdout_ids), dataset_path=dataset_path,
    )
    dataset.write(output)
    return dataset


def evaluate_from_files(
    *, dataset: Path, results: Path, output: Path, repeats: int = 3,
    pricing_per_million: Mapping[str, float] | None = None,
) -> dict:
    """Score saved measurements against a protected dataset and write reports."""
    from .evaluation import evaluate_measurements, write_evaluation_report

    prepared = HLEEvaluationDataset.read(dataset)
    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = evaluate_measurements(prepared, records, expected_repeats=repeats,
        pricing_per_million=pricing_per_million)
    write_evaluation_report(output, report)
    return report


def calibrate_from_files(
    *, manifest: Path, requests: Path, config: Path, output: Path,
    api_key: str = "", repeats: int = 3,
) -> dict:
    """Execute both configured arms; callers explicitly supply the credential."""
    from .batch import run_calibration
    from .calibration import CalibrationManifest
    from .contracts import JudgmentRequest
    from .runtime import MeasurementConfig, MeasurementJudge

    manifest_value = CalibrationManifest.read(manifest)
    request_values = tuple(JudgmentRequest.from_dict(json.loads(line))
        for line in requests.read_text(encoding="utf-8").splitlines() if line.strip())
    manifest_value.validate_requests(request_values)
    config_value = MeasurementConfig(**json.loads(config.read_text(encoding="utf-8")))
    callbacks = {}
    for arm in ("pi", "direct"):
        judge = MeasurementJudge(config_value, arm=arm, api_key=api_key)

        def measure(request, execution_id, output, judge=judge):
            return judge.judge(request, execution_id=execution_id, output_dir=output)

        callbacks[arm] = measure
    return run_calibration(manifest_value, request_values, callbacks,
        output=output, repeats=repeats)


def read_jsonl(path: Path) -> list[Mapping[str, object]]:
    rows: list[Mapping[str, object]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, Mapping):
            raise ValueError(f"{path}:{number} must contain a JSON object")
        rows.append(value)
    return rows


def read_solver_records(path: Path) -> list[Mapping[str, object]]:
    """Read Diana JSONL or a native result store containing ``tasks/*.json``."""

    if path.is_dir():
        task_dir = path / "tasks" if (path / "tasks").is_dir() else path
        files = sorted(task_dir.glob("*.json"))
        if not files:
            raise ValueError(f"{path} contains no task JSON records")
        rows = []
        for file in files:
            rows.extend(read_solver_records(file))
        return rows
    if path.suffix == ".jsonl":
        return read_jsonl(path)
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

