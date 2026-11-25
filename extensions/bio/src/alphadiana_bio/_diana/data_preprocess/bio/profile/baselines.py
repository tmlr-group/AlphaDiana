"""Cell-mean and train-mean baselines plus metric validity regression checks."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from alphadiana.scorer.bio.profile_metrics import (
    ProfileAggregateMetrics,
    evaluate_profile_predictions,
)
from alphadiana.scorer.bio.profile_models import ProfileSubmission

from .linear_baseline import (
    DEFAULT_LINEAR_PCA_DIM,
    DEFAULT_LINEAR_RIDGE_LAMBDA,
    GeneEmbeddingResult,
    LinearAdditiveFitResult,
    compute_canonical_train_mean,
    compute_linear_additive_predictions,
    compute_pca_gene_embedding,
    fit_linear_additive_baseline,
)


def compute_cell_mean_predictions(
    ctrl_mean: np.ndarray | Iterable[float],
    perturbation_ids: Sequence[str],
) -> dict[str, np.ndarray]:
    """Cell-mean baseline: predict ``mu_ctrl`` for every held-out perturbation."""
    ctrl = _as_real_finite_1d(ctrl_mean, "ctrl_mean")
    if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
        raise ValueError("perturbation_ids must be a non-empty sequence of strings")
    return {pert: ctrl.copy() for pert in perturbation_ids}


def compute_train_mean_predictions(
    train_profiles: Mapping[str, np.ndarray | Iterable[float]] | np.ndarray,
    perturbation_ids: Sequence[str],
) -> dict[str, np.ndarray]:
    """Train-mean baseline: predict the training-set perturbation mean for every perturbation."""
    if isinstance(train_profiles, Mapping):
        if not train_profiles:
            raise ValueError("train_profiles must not be empty")
        ordered_vectors = [
            _as_real_finite_1d(train_profiles[key], "train_profiles entry")
            for key in sorted(train_profiles)
        ]
        mean_vec = compute_canonical_train_mean(ordered_vectors)
    else:
        raw = np.asarray(train_profiles)
        if raw.ndim != 2 or raw.shape[0] == 0 or raw.shape[1] == 0:
            raise ValueError("train_profiles must form a non-empty 2-D array (n_train, n_genes)")
        if raw.dtype == np.bool_ or not (
            np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
        ):
            raise TypeError("train_profiles must contain real numbers")
        matrix = raw.astype(np.float64, copy=False)
        if not np.all(np.isfinite(matrix)):
            raise ValueError("train_profiles contains non-finite values")
        mean_vec = np.mean(matrix, axis=0)
    if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
        raise ValueError("perturbation_ids must be a non-empty sequence of strings")
    return {pert: mean_vec.copy() for pert in perturbation_ids}


def _as_real_finite_1d(value: np.ndarray | Iterable[float], label: str) -> np.ndarray:
    if isinstance(value, (str, bytes, Mapping)):
        raise TypeError(f"{label} must be a 1-D sequence of real numbers")
    raw = value if isinstance(value, np.ndarray) else np.asarray(list(value))
    if raw.ndim != 1 or raw.size == 0:
        raise ValueError(f"{label} must be a non-empty finite 1-D vector")
    if raw.dtype == np.bool_ or not (
        np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
    ):
        raise TypeError(f"{label} must contain real numbers")
    arr = raw.astype(np.float64, copy=False)
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{label} must be a non-empty finite 1-D vector")
    return arr


def build_baseline_submission(
    predictions: Mapping[str, np.ndarray],
    evaluation_index: Sequence[str],
    *,
    gene_axis_digest: str,
    expected_n_genes: int,
) -> ProfileSubmission:
    """Wrap baseline predictions into a validated :class:`ProfileSubmission`."""
    return ProfileSubmission.validate(
        predictions,
        evaluation_index,
        gene_axis_digest=gene_axis_digest,
        expected_gene_axis_digest=gene_axis_digest,
        expected_n_genes=expected_n_genes,
    )


@dataclass(frozen=True, slots=True)
class CellMeanValidityReport:
    """Measured validity check verifying the contrast between All-p, p_delta, and PDS."""

    metrics: ProfileAggregateMetrics
    min_all_gene_pearson: float
    max_abs_p_delta: float
    max_pds_deviation: float
    passed: bool


def check_cell_mean_metric_validity(
    *,
    ctrl_mean: np.ndarray,
    true_profiles: np.ndarray,
    de_indices: Sequence[np.ndarray | Sequence[int]],
    min_all_gene_pearson: float,
    max_abs_p_delta: float = 1e-9,
    max_pds_deviation: float = 1e-9,
) -> CellMeanValidityReport:
    """Verify that ``cell_mean`` scores high on All-p, ~0 on p_delta, and ~0.5 on PDS.

    Thresholds must be derived from measured values rather than copied verbatim
    from external papers.
    """
    ctrl = _as_real_finite_1d(ctrl_mean, "ctrl_mean")
    if isinstance(true_profiles, (str, bytes, Mapping)):
        raise TypeError("true_profiles must be a 2-D array of real numbers")
    raw_true = np.asarray(true_profiles)
    if raw_true.ndim != 2 or raw_true.shape[0] < 2 or raw_true.shape[1] != ctrl.shape[0]:
        raise ValueError("true_profiles must have shape (n_perts >= 2, n_genes)")
    if raw_true.dtype == np.bool_ or not (
        np.issubdtype(raw_true.dtype, np.integer) or np.issubdtype(raw_true.dtype, np.floating)
    ):
        raise TypeError("true_profiles must contain real numbers")
    true_mat = raw_true.astype(np.float64, copy=False)
    if not np.all(np.isfinite(true_mat)):
        raise ValueError("true_profiles contains non-finite values")
    cell_mean_view = np.broadcast_to(ctrl[None, :], true_mat.shape)
    metrics = evaluate_profile_predictions(
        ctrl,
        true_mat,
        cell_mean_view,
        de_indices,
        des_status="deferred",
        on_constant_pred_delta="zero",
    )
    passed = (
        metrics.all_gene_pearson >= min_all_gene_pearson
        and abs(metrics.p_delta_top20) <= max_abs_p_delta
        and abs(metrics.pds - 0.5) <= max_pds_deviation
    )
    return CellMeanValidityReport(
        metrics=metrics,
        min_all_gene_pearson=min_all_gene_pearson,
        max_abs_p_delta=max_abs_p_delta,
        max_pds_deviation=max_pds_deviation,
        passed=passed,
    )


__all__ = [
    "DEFAULT_LINEAR_PCA_DIM",
    "DEFAULT_LINEAR_RIDGE_LAMBDA",
    "CellMeanValidityReport",
    "GeneEmbeddingResult",
    "LinearAdditiveFitResult",
    "build_baseline_submission",
    "check_cell_mean_metric_validity",
    "compute_cell_mean_predictions",
    "compute_linear_additive_predictions",
    "compute_pca_gene_embedding",
    "compute_train_mean_predictions",
    "fit_linear_additive_baseline",
]
