"""PerturbHD-compatible aggregate Bio ranking metrics.

This module is intended for the protected evaluator image. Workflow code should
use :mod:`sandbox` and must never load labels into the agent process.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from .models import EvaluationKey, RankingSubmission


@dataclass(frozen=True)
class AggregateMetrics:
    recall_at_budget: float
    recall_at_fdr: float

    def __post_init__(self) -> None:
        for value in (self.recall_at_budget, self.recall_at_fdr):
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError("aggregate recalls must be finite values in [0, 1]")

    def to_wire(self) -> dict[str, float]:
        return {
            "recall_at_budget": self.recall_at_budget,
            "recall_at_fdr": self.recall_at_fdr,
        }


@dataclass(frozen=True)
class PhenotypeMetrics:
    """Protected upstream-compatible detail; never returned to the Agent."""

    recall_at_budget: float
    recall_at_fdr: float
    realized_fdr: float | None
    n_selected: float
    total_perts: int
    total_hits: int


@dataclass(frozen=True)
class PerturbHDEvaluation:
    aggregate: AggregateMetrics
    per_phenotype: Mapping[str, PhenotypeMetrics]


def evaluate_perturb_hd(
    submission: RankingSubmission,
    labels: Mapping[EvaluationKey | tuple[str, str], bool | int],
    *,
    budget: float = 0.05,
    fdr: float = 0.20,
    tie_permutations: int = 100,
    seed: int = 0,
) -> AggregateMetrics:
    """Macro-average both metrics across phenotypes.

    Budget ties use their exact all-order expectation. FDR ties use fixed-seed
    Monte Carlo permutations, matching PerturbHD's retrospective evaluator.
    """
    return evaluate_perturb_hd_details(
        submission,
        labels,
        budget=budget,
        fdr=fdr,
        tie_permutations=tie_permutations,
        seed=seed,
    ).aggregate


def evaluate_perturb_hd_details(
    submission: RankingSubmission,
    labels: Mapping[EvaluationKey | tuple[str, str], bool | int],
    *,
    budget: float = 0.05,
    fdr: float = 0.20,
    tie_permutations: int = 100,
    seed: int = 0,
) -> PerturbHDEvaluation:
    """Return protected per-phenotype results plus the public aggregates."""

    if not 0 <= budget <= 1 or not 0 <= fdr <= 1:
        raise ValueError("budget and fdr must be in [0, 1]")
    if tie_permutations <= 0:
        raise ValueError("tie_permutations must be positive")
    parsed_labels = {_as_key(key): _label(value) for key, value in labels.items()}
    keys = tuple(row.key for row in submission.rows)
    if set(keys) != set(parsed_labels) or len(keys) != len(parsed_labels):
        raise ValueError("labels do not exactly cover the validated ranking")

    grouped: dict[str, list[tuple[float, bool]]] = {}
    for row in submission.rows:
        grouped.setdefault(row.pheno, []).append((row.hit_score, parsed_labels[row.key]))

    budgets: list[float] = []
    fdrs: list[float] = []
    details: dict[str, PhenotypeMetrics] = {}
    rng = np.random.default_rng(seed)
    # PerturbHD casts phenotype to a category before grouping, which gives a
    # lexical group order. This matters because its tie Monte Carlo shares one
    # RNG across phenotypes.
    for phenotype in sorted(grouped):
        values = grouped[phenotype]
        positives = sum(label for _, label in values)
        if positives == 0:
            raise ValueError("each phenotype must contain at least one positive label")
        recall_budget = _recall_at_budget(values, positives, budget)
        fdr_result = _recall_at_fdr(values, positives, fdr, tie_permutations, rng)
        budgets.append(recall_budget)
        fdrs.append(fdr_result.recall)
        details[phenotype] = PhenotypeMetrics(
            recall_at_budget=recall_budget,
            recall_at_fdr=fdr_result.recall,
            realized_fdr=fdr_result.realized_fdr,
            n_selected=fdr_result.n_selected,
            total_perts=len(values),
            total_hits=positives,
        )
    aggregate = AggregateMetrics(sum(budgets) / len(budgets), sum(fdrs) / len(fdrs))
    return PerturbHDEvaluation(aggregate, MappingProxyType(details))


def _recall_at_budget(values: list[tuple[float, bool]], positives: int, budget: float) -> float:
    take = math.ceil(budget * len(values))
    # PerturbHD includes zero in its budget curve and defines it as selecting
    # no candidates. Handle it before looking up a cutoff score.
    if take == 0:
        return 0.0
    ranked = sorted(values, key=lambda item: item[0], reverse=True)
    boundary = ranked[take - 1][0]
    above = [label for score, label in ranked if score > boundary]
    tied = [label for score, label in ranked if score == boundary]
    slots = take - len(above)
    expected_hits = sum(above) + slots * sum(tied) / len(tied)
    return expected_hits / positives


def _recall_at_fdr(
    values: list[tuple[float, bool]],
    positives: int,
    target: float,
    permutations: int,
    rng: np.random.Generator,
) -> _FdrMetrics:
    ranked = sorted(values, key=lambda item: item[0], reverse=True)
    has_ties = len({score for score, _ in values}) != len(values)
    if not has_ties:
        # The official evaluator does not consume RNG for a no-tie phenotype.
        recall, realized_fdr, selected = _fdr_trial(
            [label for _, label in ranked], positives, target
        )
        return _FdrMetrics(recall, realized_fdr, float(selected))

    scores = np.asarray([score for score, _ in ranked], dtype=float)
    base_hits = np.asarray([label for _, label in ranked], dtype=bool)
    # np.unique returns scores in ascending order. PerturbHD consumes RNG in
    # that group order even though the ranked rows themselves are descending.
    tie_indices = [np.flatnonzero(scores == score) for score in np.unique(scores)]
    total_recall = 0.0
    total_realized_fdr = 0.0
    total_selected = 0
    valid_trials = 0
    for _ in range(permutations):
        hits = base_hits.copy()
        for indices in tie_indices:
            if len(indices) > 1:
                hits[indices] = rng.permutation(hits[indices])
        recall, realized_fdr, selected = _fdr_trial(hits.tolist(), positives, target)
        total_recall += recall
        if realized_fdr is not None:
            total_realized_fdr += realized_fdr
            total_selected += selected
            valid_trials += 1
    return _FdrMetrics(
        recall=total_recall / permutations,
        realized_fdr=(total_realized_fdr / valid_trials if valid_trials else None),
        n_selected=(total_selected / valid_trials if valid_trials else 0.0),
    )


@dataclass(frozen=True)
class _FdrMetrics:
    recall: float
    realized_fdr: float | None
    n_selected: float


def _fdr_trial(
    labels: list[bool], positives: int, target: float
) -> tuple[float, float | None, int]:
    """Return recall plus PerturbHD's last-valid-cutoff metadata."""

    hits = 0
    recall = 0.0
    realized_fdr: float | None = None
    selected = 0
    for tested, label in enumerate(labels, 1):
        hits += label
        empirical_fdr = (tested - hits) / tested
        if empirical_fdr <= target:
            recall = hits / positives
            realized_fdr = empirical_fdr
            selected = tested
    return recall, realized_fdr, selected


def _as_key(value: EvaluationKey | tuple[str, str]) -> EvaluationKey:
    if isinstance(value, EvaluationKey):
        return value
    if isinstance(value, tuple) and len(value) == 2:
        return EvaluationKey(*value)
    raise TypeError("label keys must be EvaluationKey or (pert, pheno) tuples")


def _label(value: bool | int) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise TypeError("labels must be bool or integer 0/1")
