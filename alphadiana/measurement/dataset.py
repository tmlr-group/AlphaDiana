"""Evaluator-owned HLE-Verified sample selection and labeling.

Public judgment requests and protected correctness labels are built together,
then persisted separately.  The judge-facing records are always constructed by
the shared allowlist projection in :mod:`contracts`; reference answers remain
only in the protected manifest.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.scorer.exact_match import ExactMatchScorer

from .calibration import CalibrationManifest, CalibrationSample, request_digest
from .contracts import ANSWER_TYPES, JudgmentRequest, project_solver_record

HLE_EVALUATION_DATASET_SCHEMA = "alphahebe.hle-measurement-dataset.v2"
HLE_VERIFIED_DATASET = "skylenage/HLE-Verified"
_REVISION = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True, slots=True)
class HLELabel:
    """One evaluator-owned deterministic correctness label."""

    correct: bool
    matching_rule: str
    rationale: str


@dataclass(frozen=True, slots=True)
class EvaluationSample:
    """Protected stratification metadata for one public request."""

    sample_id: str
    item_id: str
    request_digest: str
    ground_truth_correct: bool
    matching_rule: str
    answer_type: str
    category: str
    solver_source: str
    source_sample_index: int

    def __post_init__(self) -> None:
        for name in ("sample_id", "item_id", "category", "solver_source"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be non-empty text")
        if type(self.source_sample_index) is not int or self.source_sample_index < 0:
            raise ValueError("source_sample_index must be a non-negative integer")
        if not re.fullmatch(r"[0-9a-f]{64}", self.request_digest):
            raise ValueError("request_digest must be a SHA-256 digest")
        if type(self.ground_truth_correct) is not bool:
            raise TypeError("ground_truth_correct must be boolean")
        if self.answer_type not in ANSWER_TYPES:
            raise ValueError("unsupported answer_type")
        expected_rule = (
            "no_answer"
            if self.matching_rule == "no_answer"
            else "multiple_choice_exact"
            if self.answer_type == "multipleChoice"
            else "normalized_exact"
        )
        if self.matching_rule != expected_rule:
            raise ValueError("matching_rule does not match answer_type")
        if self.matching_rule == "no_answer" and self.ground_truth_correct:
            raise ValueError("no_answer samples must be incorrect")

    def to_dict(self) -> dict[str, object]:
        return {
            "sample_id": self.sample_id,
            "item_id": self.item_id,
            "request_digest": self.request_digest,
            "ground_truth_correct": self.ground_truth_correct,
            "matching_rule": self.matching_rule,
            "answer_type": self.answer_type,
            "category": self.category,
            "solver_source": self.solver_source,
            "source_sample_index": self.source_sample_index,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> EvaluationSample:
        expected = {
            "sample_id",
            "item_id",
            "request_digest",
            "ground_truth_correct",
            "matching_rule",
            "answer_type",
            "category",
            "solver_source",
            "source_sample_index",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("protected sample fields do not match the dataset schema")
        return cls(**dict(value))


@dataclass(frozen=True, slots=True)
class HLEEvaluationDataset:
    """Fixed public requests plus an evaluator-only calibration manifest."""

    manifest: CalibrationManifest
    calibration_requests: tuple[JudgmentRequest, ...]
    holdout_requests: tuple[JudgmentRequest, ...]
    samples: tuple[EvaluationSample, ...]
    dropped_outside_hle: int = 0
    schema_version: str = HLE_EVALUATION_DATASET_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != HLE_EVALUATION_DATASET_SCHEMA:
            raise ValueError("unsupported HLE evaluation dataset schema")
        for name in ("calibration_requests", "holdout_requests", "samples"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if type(self.dropped_outside_hle) is not int or self.dropped_outside_hle < 0:
            raise ValueError("dropped_outside_hle must be a non-negative integer")
        requests = self.calibration_requests + self.holdout_requests
        if not requests:
            raise ValueError("evaluation dataset must contain requests")
        if len({request.sample_id for request in requests}) != len(requests):
            raise ValueError("request sample IDs must be unique")
        metadata = {sample.sample_id: sample for sample in self.samples}
        frozen = {
            sample.sample_id: sample for sample in self.manifest.calibration + self.manifest.holdout
        }
        if len(metadata) != len(self.samples) or set(metadata) != {
            request.sample_id for request in requests
        }:
            raise ValueError("protected sample metadata must bind every request exactly once")
        for request in requests:
            sample = metadata[request.sample_id]
            entry = frozen.get(request.sample_id)
            if entry is None or any(
                getattr(sample, field) != getattr(entry, field)
                for field in ("item_id", "request_digest", "ground_truth_correct", "matching_rule")
            ):
                raise ValueError("protected sample metadata differs from the frozen manifest")
            if (
                sample.item_id != request.item_id
                or sample.request_digest != request_digest(request)
                or sample.answer_type != request.answer_type
            ):
                raise ValueError("protected sample metadata does not bind its request")
        self.manifest.validate_requests(self.calibration_requests)
        holdout = {sample.sample_id: sample for sample in self.manifest.holdout}
        if set(holdout) != {request.sample_id for request in self.holdout_requests}:
            raise ValueError("holdout requests do not match the frozen manifest")
        for request in self.holdout_requests:
            sample = holdout[request.sample_id]
            if request.scope != "holdout" or request_digest(request) != sample.request_digest:
                raise ValueError("holdout request differs from the frozen manifest")

    @property
    def dataset_revision(self) -> str:
        return self.manifest.dataset_revision

    def protected_dict(self) -> dict[str, object]:
        """Return evaluator-only metadata; never send this object to a judge."""

        return {
            "schema_version": self.schema_version,
            "manifest": self.manifest.to_dict(),
            "samples": [sample.to_dict() for sample in self.samples],
            "dropped_outside_hle": self.dropped_outside_hle,
        }

    def write(self, output: Path) -> None:
        """Write public requests separately from the mode-0600 protected manifest."""

        output = Path(output)
        output.mkdir(parents=True, exist_ok=False, mode=0o700)
        for name, requests in (
            ("calibration-requests.jsonl", self.calibration_requests),
            ("holdout-requests.jsonl", self.holdout_requests),
        ):
            with (output / name).open("x", encoding="utf-8") as stream:
                for request in requests:
                    stream.write(request.to_json() + "\n")
        protected = output / "protected-manifest.json"
        protected.write_text(
            json.dumps(self.protected_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        protected.chmod(0o600)
        runner_manifest = output / "runner-manifest.json"
        runner_manifest.write_text(
            json.dumps(self.manifest.to_dict(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        runner_manifest.chmod(0o600)

    @classmethod
    def read(cls, directory: Path) -> HLEEvaluationDataset:
        """Read an evaluator-owned bundle and revalidate every request binding."""

        directory = Path(directory)
        protected = json.loads((directory / "protected-manifest.json").read_text(encoding="utf-8"))
        expected = {"schema_version", "manifest", "samples", "dropped_outside_hle"}
        if not isinstance(protected, dict) or set(protected) != expected:
            raise ValueError("protected manifest fields do not match the dataset schema")

        def read_requests(name: str) -> tuple[JudgmentRequest, ...]:
            with (directory / name).open(encoding="utf-8") as stream:
                return tuple(
                    JudgmentRequest.from_dict(json.loads(line))
                    for line in stream
                    if line.strip()
                )

        samples = protected["samples"]
        if not isinstance(samples, list):
            raise ValueError("protected samples must be an array")
        return cls(
            manifest=CalibrationManifest.from_dict(protected["manifest"]),
            calibration_requests=read_requests("calibration-requests.jsonl"),
            holdout_requests=read_requests("holdout-requests.jsonl"),
            samples=tuple(EvaluationSample.from_dict(sample) for sample in samples),
            dropped_outside_hle=protected["dropped_outside_hle"],
            schema_version=protected["schema_version"],
        )

    def exact_match_audit(
        self,
        tasks: Sequence[BenchmarkTask],
        *,
        sample_size: int = 20,
    ) -> dict[str, object]:
        """Select a deterministic protected audit sheet for exact-match mismatches.

        This output contains reference answers and must remain evaluator-only.
        A human reviewer records whether Diana's deterministic mismatch is
        normalization noise in ``label_noise``; the summary helper then estimates
        its rate.
        """

        if type(sample_size) is not int or sample_size < 1:
            raise ValueError("sample_size must be a positive integer")
        task_by_id: dict[str, BenchmarkTask] = {}
        for task in tasks:
            if not isinstance(task, BenchmarkTask):
                raise TypeError("tasks must contain BenchmarkTask records")
            for identity in (task.task_id, str(task.metadata.get("item_id", ""))):
                if identity:
                    task_by_id[identity] = task
        request_by_sample = {request.sample_id: request for request in self.calibration_requests}
        calibration_ids = {request.sample_id for request in self.calibration_requests}
        selected = sorted(
            (
                sample
                for sample in self.samples
                if sample.sample_id in calibration_ids
                and sample.answer_type == "exactMatch"
                and not sample.ground_truth_correct
            ),
            key=lambda sample: sample.sample_id,
        )
        missing_tasks = sorted(
            {sample.item_id for sample in selected if sample.item_id not in task_by_id}
        )
        if missing_tasks:
            raise ValueError(f"audit is missing HLE tasks: {missing_tasks}")
        return {
            "schema_version": "alphahebe.exact-match-audit.v1",
            "manifest_digest": self.manifest.digest,
            "population": len(selected),
            "rows": [
                {
                    "sample_id": sample.sample_id,
                    "request_digest": sample.request_digest,
                    "reference_answer": str(task_by_id[sample.item_id].ground_truth),
                    "solver_final_answer": request_by_sample[sample.sample_id].solver_final_answer,
                    "label_noise": None,
                    "notes": "",
                }
                for sample in selected[:sample_size]
            ],
        }


def label_hle_answer(task: BenchmarkTask, answer: object) -> HLELabel:
    """Create the issue-defined label with Diana's pinned normalization."""

    answer_type = str(task.metadata.get("answer_type", ""))
    if answer_type not in ANSWER_TYPES:
        raise ValueError("HLE task must be multipleChoice or exactMatch")
    predicted = "" if answer is None else str(answer)
    if not predicted.strip():
        return HLELabel(False, "no_answer", "No extractable final answer.")
    result = ExactMatchScorer().score(task, SimpleNamespace(answer=predicted))
    matching_rule = (
        "multiple_choice_exact" if answer_type == "multipleChoice" else "normalized_exact"
    )
    return HLELabel(bool(result.correct), matching_rule, str(result.rationale))


def build_hle_evaluation_dataset(
    tasks: Sequence[BenchmarkTask],
    solver_records: Sequence[Mapping[str, object]],
    *,
    dataset_revision: str,
    calibration_item_ids: Sequence[str],
    holdout_item_ids: Sequence[str],
    dataset_path: str = HLE_VERIFIED_DATASET,
) -> HLEEvaluationDataset:
    """Align solver records to text-only HLE tasks and freeze both splits.

    Explicit task/item IDs are preferred.  Records without a usable identity
    may match by exact problem text.  Unmatched records are counted and dropped;
    ambiguous problem text is rejected.  Multiple responses for one item always
    inherit that item's split.
    """

    if not _REVISION.fullmatch(dataset_revision):
        raise ValueError("dataset_revision must be an immutable 40-character revision")
    if not isinstance(dataset_path, str) or not dataset_path.strip():
        raise ValueError("dataset_path must be non-empty text")
    tasks = tuple(tasks)
    records = tuple(solver_records)
    if not tasks or not records:
        raise ValueError("tasks and solver_records must both be non-empty")
    by_id: dict[str, BenchmarkTask] = {}
    by_problem: dict[str, BenchmarkTask] = {}
    ambiguous_problems: set[str] = set()
    for task in tasks:
        if not isinstance(task, BenchmarkTask):
            raise TypeError("tasks must contain BenchmarkTask records")
        if task.attachments:
            continue
        metadata = task.metadata
        if metadata.get("source") != dataset_path:
            continue
        if metadata.get("revision") not in (None, dataset_revision):
            raise ValueError("HLE task revision does not match the requested snapshot")
        if metadata.get("answer_type") not in ANSWER_TYPES:
            continue
        for identity in (task.task_id, str(metadata.get("item_id", ""))):
            if identity:
                if identity in by_id and by_id[identity] is not task:
                    raise ValueError(f"duplicate HLE item identity {identity!r}")
                by_id[identity] = task
        if task.problem in by_problem:
            ambiguous_problems.add(task.problem)
        else:
            by_problem[task.problem] = task
    for problem in ambiguous_problems:
        by_problem.pop(problem, None)
    if not by_id:
        raise ValueError("no supported text-only HLE tasks were supplied")

    calibration_ids = _resolve_split_ids(calibration_item_ids, by_id)
    holdout_ids = _resolve_split_ids(holdout_item_ids, by_id)
    if not calibration_ids:
        raise ValueError("calibration_item_ids must not be empty")
    if calibration_ids & holdout_ids:
        raise ValueError("calibration and holdout item IDs overlap")

    next_index: dict[str, int] = {}
    next_source_index: dict[tuple[str, str], int] = {}
    source_samples: set[tuple[str, str, int]] = set()
    requests: list[JudgmentRequest] = []
    samples: list[EvaluationSample] = []
    dropped = 0
    for raw_record in records:
        if not isinstance(raw_record, Mapping):
            raise TypeError("solver_records must contain mappings")
        task = _match_task(raw_record, by_id, by_problem)
        if task is None or task.task_id not in calibration_ids | holdout_ids:
            dropped += 1
            continue
        solver_source = _solver_source(raw_record)
        source_key = (task.task_id, solver_source)
        source_index = raw_record.get("sample_index")
        if source_index is None:
            source_index = next_source_index.get(source_key, 0)
        if type(source_index) is not int or source_index < 0:
            raise ValueError("sample_index must be a non-negative integer")
        source_identity = (*source_key, source_index)
        if source_identity in source_samples:
            raise ValueError("solver records produce duplicate samples within one source")
        source_samples.add(source_identity)
        next_source_index[source_key] = max(next_source_index.get(source_key, 0), source_index + 1)
        # Native sample indices are local to each solver run. Assign a unique
        # measurement index in frozen input order and retain the source index
        # only in the evaluator-owned metadata.
        sample_index = next_index.get(task.task_id, 0)
        next_index[task.task_id] = sample_index + 1
        prepared = dict(raw_record)
        prepared.update(
            {
                "task_id": task.task_id,
                "sample_index": sample_index,
                "problem": task.problem,
                "answer_type": task.metadata["answer_type"],
                "solver_id": str(raw_record.get("solver_id") or solver_source),
            }
        )
        scope = "calibration" if task.task_id in calibration_ids else "holdout"
        request = project_solver_record(
            prepared,
            dataset_revision=dataset_revision,
            scope=scope,
            solver_trajectory_ref=prepared.get("solver_trajectory_ref"),
        )
        label = label_hle_answer(task, request.solver_final_answer)
        category = str(task.metadata.get("category") or "uncategorized")
        sample = EvaluationSample(
            sample_id=request.sample_id,
            item_id=request.item_id,
            request_digest=request_digest(request),
            ground_truth_correct=label.correct,
            matching_rule=label.matching_rule,
            answer_type=request.answer_type,
            category=category,
            solver_source=solver_source,
            source_sample_index=source_index,
        )
        requests.append(request)
        samples.append(sample)

    missing = (calibration_ids | holdout_ids) - {request.item_id for request in requests}
    if missing:
        raise ValueError(f"frozen split items have no solver records: {sorted(missing)}")
    calibration_requests = tuple(request for request in requests if request.scope == "calibration")
    holdout_requests = tuple(request for request in requests if request.scope == "holdout")
    if not calibration_requests:
        raise ValueError("no solver records matched the calibration split")
    sample_by_id = {sample.sample_id: sample for sample in samples}
    calibration_labels = [
        sample_by_id[request.sample_id].ground_truth_correct for request in calibration_requests
    ]
    if sum(calibration_labels) * 2 != len(calibration_labels):
        raise ValueError(
            "calibration solver responses must be balanced between correct and incorrect labels"
        )
    manifest_entries = {
        sample.sample_id: CalibrationSample(
            sample.sample_id,
            sample.item_id,
            sample.request_digest,
            sample.ground_truth_correct,
            sample.matching_rule,
        )
        for sample in samples
    }
    manifest = CalibrationManifest(
        dataset_revision,
        tuple(manifest_entries[request.sample_id] for request in calibration_requests),
        tuple(manifest_entries[request.sample_id] for request in holdout_requests),
    )
    return HLEEvaluationDataset(
        manifest,
        calibration_requests,
        holdout_requests,
        tuple(samples),
        dropped,
    )


def _resolve_split_ids(values: Sequence[str], by_id: Mapping[str, BenchmarkTask]) -> set[str]:
    if isinstance(values, (str, bytes)):
        raise TypeError("split item IDs must be a sequence, not text")
    resolved: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("split item IDs must be non-empty text")
        task = by_id.get(value)
        if task is None:
            raise ValueError(f"split contains unknown HLE item {value!r}")
        resolved.add(task.task_id)
    return resolved


def _match_task(
    record: Mapping[str, object],
    by_id: Mapping[str, BenchmarkTask],
    by_problem: Mapping[str, BenchmarkTask],
) -> BenchmarkTask | None:
    matched = None
    for key in ("task_id", "item_id"):
        value = record.get(key)
        if isinstance(value, str) and value in by_id:
            task = by_id[value]
            if matched is not None and matched is not task:
                raise ValueError("solver record has conflicting task identities")
            matched = task
    problem = record.get("problem", record.get("task"))
    if matched is not None:
        if isinstance(problem, str) and problem != matched.problem:
            raise ValueError("solver record problem does not match its task identity")
        return matched
    return by_problem.get(problem) if isinstance(problem, str) else None


def _solver_source(record: Mapping[str, object]) -> str:
    value: Any = record.get("solver_source") or record.get("agent_name") or record.get("solver_id")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("solver record must declare solver_source, agent_name, or solver_id")
    return value.strip()


def summarize_exact_match_audit(audit: Mapping[str, object]) -> dict[str, object]:
    """Summarize a completed evaluator-only normalization-noise audit."""

    if not isinstance(audit, Mapping) or audit.get("schema_version") != (
        "alphahebe.exact-match-audit.v1"
    ):
        raise ValueError("unsupported exact-match audit schema")
    rows = audit.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("audit must contain at least one sampled row")
    decisions: list[bool] = []
    for row in rows:
        if not isinstance(row, Mapping) or type(row.get("label_noise")) is not bool:
            raise ValueError("every audit row must have a boolean label_noise decision")
        decisions.append(row["label_noise"])
    noisy = sum(decisions)
    return {
        "schema_version": "alphahebe.exact-match-audit-summary.v1",
        "manifest_digest": audit.get("manifest_digest"),
        "audited": len(decisions),
        "normalization_noise": noisy,
        "estimated_noise_rate": noisy / len(decisions),
    }


__all__ = [
    "EvaluationSample",
    "HLEEvaluationDataset",
    "HLELabel",
    "HLE_EVALUATION_DATASET_SCHEMA",
    "HLE_VERIFIED_DATASET",
    "build_hle_evaluation_dataset",
    "label_hle_answer",
    "summarize_exact_match_audit",
]
