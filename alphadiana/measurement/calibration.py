"""Protected calibration manifest; never pass its labels to the judge."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .contracts import JudgmentRequest, judgment_request_digest

CALIBRATION_SCHEMA = "alphahebe.measurement-calibration.v1"
MATCHING_RULES = frozenset({"multiple_choice_exact", "normalized_exact", "no_answer"})


def request_digest(request: JudgmentRequest) -> str:
    """Bind the exact public request, including its versioned wire schema."""
    return judgment_request_digest(request)


@dataclass(frozen=True, slots=True)
class CalibrationSample:
    """One frozen solver response and its evaluator-owned correctness label."""

    sample_id: str
    item_id: str
    request_digest: str
    ground_truth_correct: bool
    matching_rule: str

    def __post_init__(self) -> None:
        for field in ("sample_id", "item_id"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be a nonempty string")
        if not isinstance(self.request_digest, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.request_digest
        ):
            raise ValueError("request_digest must be a SHA-256 digest")
        if type(self.ground_truth_correct) is not bool:
            raise ValueError("ground_truth_correct must be a boolean")
        if self.matching_rule not in MATCHING_RULES:
            raise ValueError("unknown matching_rule")
        if self.matching_rule == "no_answer" and self.ground_truth_correct:
            raise ValueError("no_answer must be labeled incorrect")

    def to_dict(self) -> dict:
        return {
            "sample_id": self.sample_id,
            "item_id": self.item_id,
            "request_digest": self.request_digest,
            "ground_truth_correct": self.ground_truth_correct,
            "matching_rule": self.matching_rule,
        }


@dataclass(frozen=True, slots=True)
class CalibrationManifest:
    """Disjoint, fixed item splits with response digests and protected labels.

    B supplies the final manifest and audits the labels. A's calibration runner
    consumes only the calibration split; this type does not authorize hold-out
    execution. Multiple solver responses for an item must stay in the same split.
    """

    dataset_revision: str
    calibration: tuple[CalibrationSample, ...]
    holdout: tuple[CalibrationSample, ...]
    schema_version: str = CALIBRATION_SCHEMA

    def __post_init__(self) -> None:
        if not isinstance(self.dataset_revision, str) or not re.fullmatch(
            r"[0-9a-f]{40}", self.dataset_revision
        ):
            raise ValueError("dataset_revision must be an immutable 40-character Git revision")
        if self.schema_version != CALIBRATION_SCHEMA:
            raise ValueError("unsupported calibration schema")
        for field in ("calibration", "holdout"):
            values = tuple(getattr(self, field))
            if not all(isinstance(value, CalibrationSample) for value in values):
                raise TypeError(f"{field} must contain CalibrationSample records")
            object.__setattr__(self, field, values)
        if not self.calibration:
            raise ValueError("calibration split must not be empty")
        all_samples = self.calibration + self.holdout
        if len({sample.sample_id for sample in all_samples}) != len(all_samples):
            raise ValueError("sample IDs must be unique across both splits")
        if {sample.item_id for sample in self.calibration} & {
            sample.item_id for sample in self.holdout
        }:
            raise ValueError("calibration and holdout item IDs overlap")

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "dataset_revision": self.dataset_revision,
            "calibration": [sample.to_dict() for sample in self.calibration],
            "holdout": [sample.to_dict() for sample in self.holdout],
        }

    @property
    def digest(self) -> str:
        payload = json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, value: dict) -> CalibrationManifest:
        if not isinstance(value, dict) or set(value) != {
            "schema_version",
            "dataset_revision",
            "calibration",
            "holdout",
        }:
            raise ValueError("manifest fields do not match the calibration schema")
        parsed = dict(value)
        for split in ("calibration", "holdout"):
            if not isinstance(value[split], list):
                raise ValueError(f"{split} must be an array")
            parsed[split] = tuple(CalibrationSample(**item) for item in value[split])
        return cls(**parsed)

    @classmethod
    def read(cls, path: Path) -> CalibrationManifest:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def validate_requests(self, requests: tuple[JudgmentRequest, ...]) -> None:
        """Reject changed, duplicated, missing or held-out requests before execution."""
        selected = {sample.sample_id: sample for sample in self.calibration}
        seen: set[str] = set()
        for request in requests:
            if not isinstance(request, JudgmentRequest):
                raise TypeError("requests must contain JudgmentRequest records")
            if request.scope != "calibration":
                raise ValueError("calibration runner requires protected calibration requests")
            if request.sample_id in seen:
                raise ValueError("duplicate judgment request")
            seen.add(request.sample_id)
            sample = selected.get(request.sample_id)
            if sample is None:
                raise ValueError("request is outside the frozen calibration split")
            if (
                request.dataset_revision != self.dataset_revision
                or request.item_id != sample.item_id
                or request_digest(request) != sample.request_digest
            ):
                raise ValueError("request differs from the frozen calibration manifest")
        if seen != set(selected):
            raise ValueError("requests do not cover the complete frozen calibration split")
