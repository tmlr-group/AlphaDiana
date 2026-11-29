"""Prepare frozen, label-free task contracts for Apollo-Bio discovery runs."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from alphadiana.scorer.bio.models import CandidateKey

TASK_PACKAGE_SCHEMA_VERSION = 2
_TASK_PACKAGE_FIELDS = frozenset(
    {
        "schema_version",
        "task_id",
        "upstream_revision",
        "split",
        "evaluation_index",
        "evaluator_contract_digest",
        "datasets",
        "budget_fraction",
        "fdr_target",
    }
)


@dataclass(frozen=True, slots=True)
class TaskPackage:
    """Everything an Agent may know about a selected benchmark task.

    Hidden hit labels and measured perturbation responses deliberately have no
    field here.  They belong to the evaluator-only sandbox input.
    """

    task_id: str
    upstream_revision: str
    split: str
    evaluation_index: tuple[CandidateKey, ...]
    evaluator_contract_digest: str
    datasets: tuple[str, ...] = ()
    budget_fraction: float = 0.05
    fdr_target: float = 0.20

    def __post_init__(self) -> None:
        for field_name in (
            "task_id",
            "upstream_revision",
            "split",
            "evaluator_contract_digest",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        index = tuple(self.evaluation_index)
        if not index:
            raise ValueError("evaluation_index must not be empty")
        if any(not isinstance(item, CandidateKey) for item in index):
            raise TypeError("evaluation_index must contain CandidateKey values")
        if len(set(index)) != len(index):
            raise ValueError("evaluation_index contains duplicate (pert, pheno) rows")
        object.__setattr__(self, "evaluation_index", index)
        datasets = tuple(self.datasets)
        if any(not isinstance(item, str) or not item.strip() for item in datasets):
            raise ValueError("datasets must contain non-empty strings")
        if len(set(datasets)) != len(datasets):
            raise ValueError("datasets must not contain duplicates")
        object.__setattr__(self, "datasets", datasets)
        for field_name in ("budget_fraction", "fdr_target"):
            value = getattr(self, field_name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0 < float(value) <= 1
            ):
                raise ValueError(f"{field_name} must be in (0, 1]")

    def manifest(self) -> dict[str, object]:
        return {
            "schema_version": TASK_PACKAGE_SCHEMA_VERSION,
            "task_id": self.task_id,
            "upstream_revision": self.upstream_revision,
            "split": self.split,
            "evaluation_index": [item.to_dict() for item in self.evaluation_index],
            "evaluator_contract_digest": self.evaluator_contract_digest,
            "datasets": list(self.datasets),
            "budget_fraction": float(self.budget_fraction),
            "fdr_target": float(self.fdr_target),
        }

    @classmethod
    def from_manifest(cls, manifest: Mapping[str, object]) -> TaskPackage:
        """Load schema v2 while refusing model-coupled schema v1 manifests."""

        if not isinstance(manifest, Mapping):
            raise TypeError("TaskPackage manifest must be a mapping")
        if any(not isinstance(field, str) for field in manifest):
            raise TypeError("TaskPackage manifest field names must be strings")
        version = manifest.get("schema_version")
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError("TaskPackage manifest requires an integer schema_version")
        if version == 1:
            raise ValueError(
                "TaskPackage schema version 1 embeds STATE model identity; "
                "rebuild it as schema version 2"
            )
        if version != TASK_PACKAGE_SCHEMA_VERSION:
            raise ValueError(f"unsupported TaskPackage schema version {version}")
        actual_fields = set(manifest)
        if actual_fields != _TASK_PACKAGE_FIELDS:
            missing = sorted(_TASK_PACKAGE_FIELDS - actual_fields)
            unknown = sorted(actual_fields - _TASK_PACKAGE_FIELDS)
            raise ValueError(
                "TaskPackage manifest fields do not match schema v2 "
                f"(missing={missing}, unknown={unknown})"
            )

        raw_index = manifest["evaluation_index"]
        if not isinstance(raw_index, list):
            raise TypeError("TaskPackage evaluation_index must be a list")
        evaluation_index: list[CandidateKey] = []
        for position, raw_row in enumerate(raw_index):
            if not isinstance(raw_row, Mapping) or set(raw_row) != {"pert", "pheno"}:
                raise ValueError(
                    f"TaskPackage evaluation_index row {position} requires pert and pheno"
                )
            pert, pheno = raw_row["pert"], raw_row["pheno"]
            if not isinstance(pert, str) or not isinstance(pheno, str):
                raise TypeError("TaskPackage evaluation_index values must be strings")
            evaluation_index.append(CandidateKey(pert, pheno))

        raw_datasets = manifest["datasets"]
        if not isinstance(raw_datasets, list) or any(
            not isinstance(dataset, str) for dataset in raw_datasets
        ):
            raise TypeError("TaskPackage datasets must be a list of strings")
        return cls(
            task_id=_manifest_string(manifest, "task_id"),
            upstream_revision=_manifest_string(manifest, "upstream_revision"),
            split=_manifest_string(manifest, "split"),
            evaluation_index=tuple(evaluation_index),
            evaluator_contract_digest=_manifest_string(manifest, "evaluator_contract_digest"),
            datasets=tuple(raw_datasets),
            budget_fraction=_manifest_number(manifest, "budget_fraction"),
            fdr_target=_manifest_number(manifest, "fdr_target"),
        )

    @property
    def digest(self) -> str:
        payload = json.dumps(
            self.manifest(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode()
        return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _manifest_string(manifest: Mapping[str, object], field: str) -> str:
    value = manifest[field]
    if not isinstance(value, str):
        raise TypeError(f"TaskPackage {field} must be a string")
    return value


def _manifest_number(manifest: Mapping[str, object], field: str) -> float:
    value = manifest[field]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"TaskPackage {field} must be a number")
    return float(value)


@dataclass(frozen=True, slots=True)
class StateCompatibilityReport:
    """Compatibility result for one already-selected task/checkpoint pair."""

    task_package_digest: str
    checkpoint_revision: str
    missing_perturbations: tuple[str, ...]
    unused_checkpoint_perturbations: tuple[str, ...]
    training_overlap_perturbations: tuple[str, ...] | None = None

    @property
    def compatible(self) -> bool:
        return (
            not self.missing_perturbations
            and self.training_overlap_perturbations is not None
            and not self.training_overlap_perturbations
        )

    def require_compatible(self) -> None:
        if self.compatible:
            return
        if self.missing_perturbations:
            preview = ", ".join(self.missing_perturbations[:5])
            suffix = "..." if len(self.missing_perturbations) > 5 else ""
            raise ValueError(
                f"STATE checkpoint does not cover the frozen evaluation index: {preview}{suffix}"
            )
        if self.training_overlap_perturbations is None:
            raise ValueError("STATE checkpoint training-set provenance was not supplied")
        if self.training_overlap_perturbations:
            preview = ", ".join(self.training_overlap_perturbations[:5])
            suffix = "..." if len(self.training_overlap_perturbations) > 5 else ""
            raise ValueError(
                "STATE checkpoint training data overlaps the frozen evaluation index: "
                f"{preview}{suffix}"
            )
        raise AssertionError("incompatible STATE report has no classified reason")


def check_state_compatibility(
    package: TaskPackage,
    supported_perturbations: Iterable[str],
    *,
    checkpoint_revision: str,
    checkpoint_training_perturbations: Iterable[str] | None = None,
) -> StateCompatibilityReport:
    """Compare without filtering either the benchmark or checkpoint vocabulary."""

    if not isinstance(package, TaskPackage):
        raise TypeError("package must be a TaskPackage")
    if not isinstance(checkpoint_revision, str) or not checkpoint_revision.strip():
        raise ValueError("checkpoint_revision must be a non-empty string")
    if isinstance(supported_perturbations, (str, bytes)):
        raise TypeError("supported_perturbations must be an iterable of strings")
    supported = frozenset(supported_perturbations)
    if any(not isinstance(item, str) or not item.strip() for item in supported):
        raise ValueError("supported_perturbations must contain non-empty strings")
    if isinstance(checkpoint_training_perturbations, (str, bytes)):
        raise TypeError("checkpoint_training_perturbations must be an iterable of strings")
    training = None
    if checkpoint_training_perturbations is not None:
        training = frozenset(checkpoint_training_perturbations)
    if training is not None and any(
        not isinstance(item, str) or not item.strip() for item in training
    ):
        raise ValueError("checkpoint_training_perturbations must contain non-empty strings")
    required = frozenset(item.pert for item in package.evaluation_index)
    return StateCompatibilityReport(
        task_package_digest=package.digest,
        checkpoint_revision=checkpoint_revision,
        missing_perturbations=tuple(sorted(required - supported)),
        unused_checkpoint_perturbations=tuple(sorted(supported - required)),
        training_overlap_perturbations=(
            None if training is None else tuple(sorted(required & training))
        ),
    )


__all__ = [
    "CandidateKey",
    "StateCompatibilityReport",
    "TASK_PACKAGE_SCHEMA_VERSION",
    "TaskPackage",
    "check_state_compatibility",
]
