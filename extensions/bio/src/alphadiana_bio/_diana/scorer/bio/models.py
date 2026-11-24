"""Public, label-free contracts for Bio ranking graders."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class CandidateKey:
    """One public row in a frozen Bio benchmark evaluation index."""

    pert: str
    pheno: str

    def __post_init__(self) -> None:
        for field_name in ("pert", "pheno"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")

    def to_dict(self) -> dict[str, str]:
        return {"pert": self.pert, "pheno": self.pheno}


# Keep the established evaluator name while CandidateKey remains the single row
# identity shared by preparation, grading, and compatibility imports.
EvaluationKey = CandidateKey


@dataclass(frozen=True)
class RankingRow:
    pert: str
    pheno: str
    hit_score: float

    @property
    def key(self) -> EvaluationKey:
        return EvaluationKey(self.pert, self.pheno)


@dataclass(frozen=True)
class RankingSubmission:
    """A ranking proven to cover a frozen index exactly once."""

    rows: tuple[RankingRow, ...]

    @classmethod
    def validate(
        cls,
        rows: Iterable[RankingRow | Mapping[str, object]],
        evaluation_index: Iterable[EvaluationKey | tuple[str, str]],
    ) -> RankingSubmission:
        expected = tuple(_key(value) for value in evaluation_index)
        if not expected:
            raise ValueError("evaluation index must not be empty")
        if len(set(expected)) != len(expected):
            raise ValueError("frozen evaluation index contains duplicate rows")

        parsed: dict[EvaluationKey, RankingRow] = {}
        for value in rows:
            row = _row(value)
            if row.key in parsed:
                raise ValueError("ranking contains duplicate evaluation rows")
            parsed[row.key] = row

        expected_set = set(expected)
        actual_set = set(parsed)
        if actual_set != expected_set:
            # Do not print keys: even an index can be protected deployment metadata.
            missing = len(expected_set - actual_set)
            extra = len(actual_set - expected_set)
            message = "ranking does not exactly cover frozen index"
            raise ValueError(f"{message} (missing={missing}, extra={extra})")
        # Canonical frozen order makes the serialized request deterministic.
        return cls(tuple(parsed[key] for key in expected))

    def to_wire(self) -> list[dict[str, object]]:
        return [
            {"pert": row.pert, "pheno": row.pheno, "hit_score": row.hit_score} for row in self.rows
        ]


def _key(value: EvaluationKey | tuple[str, str]) -> EvaluationKey:
    if isinstance(value, EvaluationKey):
        return value
    if isinstance(value, tuple) and len(value) == 2:
        return EvaluationKey(value[0], value[1])
    raise TypeError("evaluation index entries must be EvaluationKey or (pert, pheno) tuples")


def _row(value: RankingRow | Mapping[str, object]) -> RankingRow:
    if isinstance(value, RankingRow):
        row = value
    elif isinstance(value, Mapping):
        if set(value) != {"pert", "pheno", "hit_score"}:
            raise ValueError("ranking rows require exactly pert, pheno, and hit_score")
        pert, pheno, score = value["pert"], value["pheno"], value["hit_score"]
        if not isinstance(pert, str) or not isinstance(pheno, str):
            raise TypeError("pert and pheno must be strings")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise TypeError("hit_score must be a real number")
        row = RankingRow(pert, pheno, float(score))
    else:
        raise TypeError("ranking rows must be RankingRow or mappings")
    if isinstance(row.hit_score, bool) or not isinstance(row.hit_score, (int, float)):
        raise TypeError("hit_score must be a real number")
    if not math.isfinite(row.hit_score):
        raise ValueError("hit_score must be finite")
    # Exercise key validation for RankingRow values too.
    _ = row.key
    return RankingRow(row.pert, row.pheno, float(row.hit_score))
