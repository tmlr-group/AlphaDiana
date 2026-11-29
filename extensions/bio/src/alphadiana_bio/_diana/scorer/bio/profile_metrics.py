"""Pure-function expression-profile prediction metrics for Bio evaluation.

This module has no filesystem or network I/O and depends only on NumPy and
SciPy. Metric definitions follow the original ``cell-gears==0.1.2`` (DE gene
selection via Welch's t-test on single-cell profiles, top-k delta Pearson) and
Virtual Cell Challenge / ``cell-eval`` (Perturbation Discrimination Score,
Differential Expression Score) implementations.

Aggregation contract (fixed):
    1. Compute each metric per held-out perturbation.
    2. Macro-average uniformly across perturbations within a dataset/cell line.
    3. Macro-average uniformly across datasets/cell lines via
       :func:`macro_average_datasets`.

Note on contrast metrics:
    ``all_gene_pearson`` is retained solely as a contrast metric and is
    **misleading** as a standalone measure of perturbation prediction quality:
    because baseline gene-to-gene expression variance dominates perturbation
    effects, a trivial ``cell_mean`` predictor (``mu_pred == mu_ctrl``) scores
    near ``1.0`` on ``all_gene_pearson`` while scoring ``0.0`` on
    ``delta_pearson_topk`` and ``0.5`` (chance) on ``pds``.

Note on out-of-scope / deferred metrics:
    - ``des`` requires single-cell expression matrices for Wilcoxon rank-sum
      testing on both ground truth and predictions. The pure set-overlap F1
      function is provided here, while evaluator-level DES is marked
      ``deferred`` when only aggregated mean profiles are available.
    - ``energy_distance`` requires single-cell distributions and is out of scope.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.spatial.distance import cdist
from scipy.stats import pearsonr, rankdata, ttest_ind

DESStatus = Literal["enabled", "deferred"]
_PDS_ROW_BLOCK = 512


@dataclass(frozen=True, slots=True)
class ProfileAggregateMetrics:
    """Aggregate-only expression-profile metrics for one dataset or macro summary.

    Per-perturbation metrics are intentionally excluded from this contract.
    """

    p_delta_top20: float
    all_gene_pearson: float
    mae: float
    pds: float
    des: float | None = None
    des_status: DESStatus = "deferred"

    def __post_init__(self) -> None:
        if self.des_status not in ("enabled", "deferred"):
            raise ValueError("des_status must be 'enabled' or 'deferred'")
        for name, value, lo, hi in (
            ("p_delta_top20", self.p_delta_top20, -1.0, 1.0),
            ("all_gene_pearson", self.all_gene_pearson, -1.0, 1.0),
            ("pds", self.pds, 0.0, 1.0),
        ):
            _check_real_finite(value, name)
            if not lo <= float(value) <= hi:
                raise ValueError(f"{name} must be in [{lo}, {hi}]")
        _check_real_finite(self.mae, "mae")
        if float(self.mae) < 0.0:
            raise ValueError("mae must be non-negative")
        if self.des_status == "deferred":
            if self.des is not None:
                raise ValueError("des must be None when des_status is 'deferred'")
        else:
            if self.des is None:
                raise ValueError("des must be provided when des_status is 'enabled'")
            _check_real_finite(self.des, "des")
            if not 0.0 <= float(self.des) <= 1.0:
                raise ValueError("des must be in [0, 1]")

    def to_wire(self) -> dict[str, float | str | None]:
        """Serialize strictly aggregate fields for wire transport."""
        return {
            "p_delta_top20": float(self.p_delta_top20),
            "all_gene_pearson": float(self.all_gene_pearson),
            "mae": float(self.mae),
            "pds": float(self.pds),
            "des": None if self.des is None else float(self.des),
            "des_status": self.des_status,
        }


def select_de_genes(
    ctrl: np.ndarray | Iterable[float],
    true: np.ndarray | Iterable[float],
    *,
    top_k: int = 20,
    method: Literal["auto", "ttest", "abs_delta"] = "auto",
    exclude_dropouts: bool = False,
) -> np.ndarray:
    """Select top-k differentially expressed gene indices from ground truth.

    This function is intended to run **inside the protected evaluator image**
    from ground-truth expression data and must never be exposed to the Agent.

    Following ``cell-gears==0.1.2`` (``gears/data_utils.py::get_DE_genes``),
    when 2-D single-cell matrices ``(n_cells, n_genes)`` are provided, genes
    are ranked by ``|t|`` from Welch's two-sample t-test (matching
    ``scanpy.tl.rank_genes_groups(..., method="t-test", rankby_abs=True)``).
    Setting ``exclude_dropouts=True`` reproduces
    ``get_dropout_non_zero_genes`` (retaining genes that are non-zero in the
    perturbed mean or zero in both perturbed and control means).

    When only 1-D aggregated mean profiles ``(n_genes,)`` are available,
    ``method="auto"`` or ``"abs_delta"`` ranks genes by ``|mu_true - mu_ctrl|``.
    Ties are broken deterministically by ascending gene index.
    """
    if isinstance(top_k, bool) or not isinstance(top_k, int):
        raise TypeError("top_k must be a positive integer")
    if top_k <= 0:
        raise ValueError("top_k must be a positive integer")
    if not isinstance(method, str) or method not in ("auto", "ttest", "abs_delta"):
        raise ValueError("method must be one of 'auto', 'ttest', 'abs_delta'")
    if not isinstance(exclude_dropouts, bool):
        raise TypeError("exclude_dropouts must be a bool")

    ctrl_arr = _as_finite_float_array(ctrl, "ctrl")
    true_arr = _as_finite_float_array(true, "true")

    if ctrl_arr.ndim != true_arr.ndim or ctrl_arr.ndim not in (1, 2):
        raise ValueError("ctrl and true must both be 1-D mean vectors or 2-D cell matrices")

    if ctrl_arr.ndim == 1:
        if method == "ttest":
            raise ValueError("method='ttest' requires 2-D single-cell matrices (n_cells, n_genes)")
        if ctrl_arr.shape != true_arr.shape:
            raise ValueError("ctrl and true must have the same number of genes")
        n_genes = ctrl_arr.shape[0]
        if n_genes < top_k:
            raise ValueError(f"cannot select top_k={top_k} DE genes from {n_genes} genes")
        mu_ctrl = ctrl_arr
        mu_true = true_arr
        scores = np.abs(mu_true - mu_ctrl)
    else:
        if ctrl_arr.shape[1] != true_arr.shape[1]:
            raise ValueError("ctrl and true must have the same number of genes")
        n_genes = ctrl_arr.shape[1]
        if n_genes < top_k:
            raise ValueError(f"cannot select top_k={top_k} DE genes from {n_genes} genes")
        if ctrl_arr.shape[0] == 0 or true_arr.shape[0] == 0:
            raise ValueError("ctrl and true matrices must contain at least one cell")
        mu_ctrl = ctrl_arr.mean(axis=0)
        mu_true = true_arr.mean(axis=0)
        resolved = "ttest" if method == "auto" else method
        if resolved == "ttest":
            if ctrl_arr.shape[0] < 2 or true_arr.shape[0] < 2:
                raise ValueError("method='ttest' requires at least 2 cells in ctrl and true")
            with np.errstate(divide="ignore", invalid="ignore"):
                t_stats = np.asarray(
                    ttest_ind(true_arr, ctrl_arr, axis=0, equal_var=False).statistic,
                    dtype=np.float64,
                )
            # Match Scanpy rank_genes_groups: undefined 0/0 statistics (NaN) map to 0.0,
            # while zero-variance non-zero shifts retain +/-inf so |t| = +inf ranks top.
            t_stats = np.where(np.isnan(t_stats), 0.0, t_stats)
            scores = np.abs(t_stats)
        else:
            scores = np.abs(mu_true - mu_ctrl)

    candidate_indices = np.arange(n_genes, dtype=np.int64)
    if exclude_dropouts:
        non_dropout = (mu_true != 0.0) | ((mu_true == 0.0) & (mu_ctrl == 0.0))
        candidate_indices = candidate_indices[non_dropout]
        if candidate_indices.size < top_k:
            raise ValueError(
                f"fewer than top_k={top_k} non-dropout genes available ({candidate_indices.size})"
            )

    cand_scores = scores[candidate_indices]
    # Lexsort sorts ascending by primary (last) key; negate score for descending,
    # breaking ties deterministically by ascending gene index.
    order = np.lexsort((candidate_indices, -cand_scores))
    return candidate_indices[order[:top_k]].astype(np.int64, copy=False)


def delta_pearson_topk(
    ctrl: np.ndarray | Iterable[float],
    true: np.ndarray | Iterable[float],
    pred: np.ndarray | Iterable[float],
    de_idx: np.ndarray | Iterable[int],
    *,
    on_constant: Literal["raise", "zero"] = "raise",
) -> float:
    """Compute Pearson(pred - ctrl, true - ctrl) restricted to ``de_idx``.

    Raises :class:`ValueError` on non-finite values, mismatched shapes, invalid
    ``de_idx``, fewer than 2 DE genes, or constant delta vectors (unless
    ``on_constant="zero"`` is explicitly requested for zero-variance predicted
    deltas such as the ``cell_mean`` baseline).
    """
    if not isinstance(on_constant, str) or on_constant not in ("raise", "zero"):
        raise ValueError("on_constant must be 'raise' or 'zero'")

    ctrl_arr = _as_1d_finite(ctrl, "ctrl")
    true_arr = _as_1d_finite(true, "true")
    pred_arr = _as_1d_finite(pred, "pred")

    if not (ctrl_arr.shape == true_arr.shape == pred_arr.shape):
        raise ValueError("ctrl, true, and pred must have identical 1-D shapes")
    n_genes = ctrl_arr.shape[0]
    idx = _validate_de_indices(de_idx, n_genes)

    with np.errstate(over="ignore", invalid="ignore"):
        delta_pred = pred_arr[idx] - ctrl_arr[idx]
        delta_true = true_arr[idx] - ctrl_arr[idx]
    if not (np.all(np.isfinite(delta_pred)) and np.all(np.isfinite(delta_true))):
        raise ValueError("delta vectors overflowed to non-finite values")

    if _is_constant(delta_true):
        raise ValueError("true delta vector on de_idx is constant; Pearson is undefined")
    if _is_constant(delta_pred):
        if on_constant == "zero":
            return 0.0
        raise ValueError("predicted delta vector on de_idx is constant; Pearson is undefined")

    return _safe_pearson(delta_pred, delta_true)


def all_gene_pearson(
    true: np.ndarray | Iterable[float],
    pred: np.ndarray | Iterable[float],
    *,
    on_constant: Literal["raise", "zero"] = "raise",
) -> float:
    """Compute all-gene Pearson(true, pred).

    Warning:
        Kept as a contrast metric only. This metric is **misleading** in
        perturbation benchmarks because baseline expression variation across
        genes dominates perturbation shifts, allowing trivial baselines such as
        ``cell_mean`` to score near ``1.0``.

    Raises :class:`ValueError` on constant vectors by default; inside aggregate
    evaluation ``on_constant="zero"`` assigns ``0.0`` when ``pred`` is constant
    (for example an all-zero fallback row) while still rejecting constant
    ground-truth vectors.
    """
    if not isinstance(on_constant, str) or on_constant not in ("raise", "zero"):
        raise ValueError("on_constant must be 'raise' or 'zero'")
    true_arr = _as_1d_finite(true, "true")
    pred_arr = _as_1d_finite(pred, "pred")
    if true_arr.shape != pred_arr.shape:
        raise ValueError("true and pred must have identical 1-D shapes")
    if true_arr.shape[0] < 2:
        raise ValueError("all_gene_pearson requires at least 2 genes")
    if _is_constant(true_arr):
        raise ValueError("constant vector has undefined Pearson correlation")
    if _is_constant(pred_arr):
        if on_constant == "zero":
            return 0.0
        raise ValueError("constant vector has undefined Pearson correlation")
    return _safe_pearson(pred_arr, true_arr)


def mae(
    true: np.ndarray | Iterable[float],
    pred: np.ndarray | Iterable[float],
) -> float:
    """Compute mean absolute error ``mean(|pred - true|)`` across all genes."""
    true_arr = _as_1d_finite(true, "true")
    pred_arr = _as_1d_finite(pred, "pred")
    if true_arr.shape != pred_arr.shape:
        raise ValueError("true and pred must have identical 1-D shapes")
    if true_arr.shape[0] == 0:
        raise ValueError("true and pred must not be empty")
    value = float(np.mean(np.abs(pred_arr - true_arr)))
    if not math.isfinite(value):
        raise ValueError("mae computation produced a non-finite value")
    return value


def pds_per_perturbation(
    true_profiles: np.ndarray | Iterable[Iterable[float]],
    pred_profiles: np.ndarray | Iterable[Iterable[float]],
    ctrl: np.ndarray | Iterable[float] | None = None,
) -> np.ndarray:
    """Compute per-perturbation Perturbation Discrimination Score (PDS) in [0, 1].

    For each held-out perturbation ``i`` among ``N >= 2`` perturbations, computes
    the L1 (Manhattan) distance ``d(i, j) = ||delta_pred_i - delta_true_j||_1``
    across all held-out truths ``j``. Ties with ``d(i, i)`` use the exact
    all-order expected rank::

        expected_rank_i = n_strictly_closer + 0.5 * n_tied_others
        PDS_i = 1.0 - expected_rank_i / (N - 1)

    A perfect match scores ``1.0``; chance (and any predictor that outputs the
    same profile for every perturbation, such as ``cell_mean`` or ``train_mean``)
    averages to ``0.5``.
    """
    true_mat = _as_2d_finite(true_profiles, "true_profiles")
    pred_mat = _as_2d_finite(pred_profiles, "pred_profiles")
    if true_mat.shape != pred_mat.shape:
        raise ValueError("true_profiles and pred_profiles must have identical 2-D shapes")
    n_perts, n_genes = true_mat.shape
    if n_perts < 2:
        raise ValueError("pds requires at least 2 perturbations")
    if n_genes < 1:
        raise ValueError("pds requires at least 1 gene")

    if ctrl is not None:
        ctrl_arr = _as_finite_float_array(ctrl, "ctrl")
        if ctrl_arr.ndim == 1:
            if ctrl_arr.shape != (n_genes,):
                raise ValueError("1-D ctrl must match the gene axis length")
            # Shared 1-D control cancels algebraically in (pred_i - ctrl) - (true_j - ctrl);
            # skipping subtraction avoids both extra (N, G) allocations and overflow.
        elif ctrl_arr.ndim == 2:
            if ctrl_arr.shape != (n_perts, n_genes):
                raise ValueError("2-D ctrl must match (n_perts, n_genes)")
            true_mat = true_mat - ctrl_arr
            pred_mat = pred_mat - ctrl_arr
            if not (np.all(np.isfinite(true_mat)) and np.all(np.isfinite(pred_mat))):
                raise ValueError("control-centered profiles overflowed to non-finite values")
        else:
            raise ValueError("ctrl must be 1-D or 2-D")

    denom = float(n_perts - 1)
    if bool(np.all(pred_mat == pred_mat[0])):
        with np.errstate(over="ignore", invalid="ignore"):
            dists = np.sum(np.abs(true_mat - pred_mat[0][None, :]), axis=1)
        if not np.all(np.isfinite(dists)):
            raise ValueError("PDS L1 distances overflowed to non-finite values")
        expected_ranks = rankdata(dists, method="average") - 1.0
        scores = (1.0 - expected_ranks / denom).astype(np.float64, copy=False)
        if not np.all(np.isfinite(scores)):
            raise ValueError("PDS produced non-finite scores")
        return scores

    expected_ranks = np.empty(n_perts, dtype=np.float64)
    for start in range(0, n_perts, _PDS_ROW_BLOCK):
        stop = min(start + _PDS_ROW_BLOCK, n_perts)
        with np.errstate(over="ignore", invalid="ignore"):
            dist_block = cdist(pred_mat[start:stop], true_mat, metric="cityblock")
        if not np.all(np.isfinite(dist_block)):
            raise ValueError("PDS L1 distances overflowed to non-finite values")
        d_self = dist_block[np.arange(stop - start), np.arange(start, stop)][:, None]
        n_less = np.sum(dist_block < d_self, axis=1)
        n_tie_others = np.sum(dist_block == d_self, axis=1) - 1
        expected_ranks[start:stop] = n_less + 0.5 * n_tie_others
    scores = (1.0 - expected_ranks / denom).astype(np.float64, copy=False)
    if not np.all(np.isfinite(scores)):
        raise ValueError("PDS produced non-finite scores")
    return scores


def pds(
    true_profiles: np.ndarray | Iterable[Iterable[float]],
    pred_profiles: np.ndarray | Iterable[Iterable[float]],
    ctrl: np.ndarray | Iterable[float] | None = None,
) -> float:
    """Compute macro-averaged Perturbation Discrimination Score (PDS) in [0, 1]."""
    scores = pds_per_perturbation(true_profiles, pred_profiles, ctrl=ctrl)
    result = float(np.mean(scores))
    if not math.isfinite(result):
        raise ValueError("PDS produced a non-finite aggregate score")
    return result


def des(
    true_de_set: Collection[str | int] | Iterable[str | int],
    pred_de_set: Collection[str | int] | Iterable[str | int],
) -> float:
    """Compute Differential Expression Score (DES) as F1 overlap of DE gene sets.

    Note:
        End-to-end DES requires single-cell expression matrices for Wilcoxon
        rank-sum DE calling on both ground truth and predicted cells. In
        mean-profile-only evaluation tracks, DES is marked ``deferred`` while
        this pure F1 helper remains available and tested.
    """
    if isinstance(true_de_set, (str, bytes)) or isinstance(pred_de_set, (str, bytes)):
        raise TypeError("DE gene sets must be collections of gene identifiers, not bare strings")
    true_set = frozenset(true_de_set)
    pred_set = frozenset(pred_de_set)
    if not true_set:
        raise ValueError("true_de_set must not be empty")
    if not pred_set:
        return 0.0
    overlap = len(true_set & pred_set)
    return float(2.0 * overlap / (len(true_set) + len(pred_set)))


def improvement_over_baseline(
    metric: float,
    baseline_metric: float,
    *,
    higher_is_better: bool = True,
    on_zero_baseline: Literal["raise", "none"] = "raise",
) -> float | None:
    """Compute percent improvement over a baseline metric.

    Returns ``100 * (metric - baseline) / |baseline|`` when
    ``higher_is_better=True``, or ``100 * (baseline - metric) / |baseline|``
    when ``higher_is_better=False`` (e.g. MAE).

    Never divides silently by zero: when ``baseline_metric == 0``, raises
    :class:`ValueError` by default (or returns ``None`` when
    ``on_zero_baseline="none"``).
    """
    if not isinstance(higher_is_better, bool):
        raise TypeError("higher_is_better must be a bool")
    if not isinstance(on_zero_baseline, str) or on_zero_baseline not in ("raise", "none"):
        raise ValueError("on_zero_baseline must be 'raise' or 'none'")
    m_val = _check_real_finite(metric, "metric")
    b_val = _check_real_finite(baseline_metric, "baseline_metric")
    if b_val == 0.0:
        if on_zero_baseline == "none":
            return None
        raise ValueError("baseline_metric is zero; percent improvement is undefined")
    delta = (m_val - b_val) if higher_is_better else (b_val - m_val)
    with np.errstate(over="ignore", invalid="ignore"):
        result = float(100.0 * delta / abs(b_val))
    if not math.isfinite(result):
        raise ValueError("percent improvement overflowed to a non-finite value")
    return result


def compute_baseline_improvements(
    candidate: ProfileAggregateMetrics,
    baseline: ProfileAggregateMetrics,
) -> dict[str, float | None]:
    """Compute percent improvement of ``candidate`` over ``baseline`` per metric.

    Returns ``None`` for any metric whose baseline value is zero (for example,
    ``p_delta_top20`` relative to ``cell_mean``) or deferred (``des``).
    """
    des_imp: float | None = None
    if (
        candidate.des_status == "enabled"
        and baseline.des_status == "enabled"
        and candidate.des is not None
        and baseline.des is not None
    ):
        des_imp = improvement_over_baseline(
            candidate.des,
            baseline.des,
            higher_is_better=True,
            on_zero_baseline="none",
        )
    return {
        "p_delta_top20": improvement_over_baseline(
            candidate.p_delta_top20,
            baseline.p_delta_top20,
            higher_is_better=True,
            on_zero_baseline="none",
        ),
        "all_gene_pearson": improvement_over_baseline(
            candidate.all_gene_pearson,
            baseline.all_gene_pearson,
            higher_is_better=True,
            on_zero_baseline="none",
        ),
        "mae": improvement_over_baseline(
            candidate.mae,
            baseline.mae,
            higher_is_better=False,
            on_zero_baseline="none",
        ),
        "pds": improvement_over_baseline(
            candidate.pds,
            baseline.pds,
            higher_is_better=True,
            on_zero_baseline="none",
        ),
        "des": des_imp,
    }


def evaluate_profile_predictions(
    ctrl_mean: np.ndarray | Iterable[float],
    true_profiles: np.ndarray | Iterable[Iterable[float]],
    pred_profiles: np.ndarray | Iterable[Iterable[float]],
    de_indices: np.ndarray | Iterable[Iterable[int]],
    *,
    des_status: DESStatus = "deferred",
    true_de_sets: Iterable[Collection[str | int]] | None = None,
    pred_de_sets: Iterable[Collection[str | int]] | None = None,
    on_constant_pred_delta: Literal["raise", "zero"] = "zero",
) -> ProfileAggregateMetrics:
    """Evaluate a complete dataset of predicted expression profiles.

    Computes each metric per held-out perturbation and macro-averages across
    perturbations. Returns strictly aggregate metrics with no per-perturbation
    detail.
    """
    ctrl_arr = _as_1d_finite(ctrl_mean, "ctrl_mean")
    true_mat = _as_2d_finite(true_profiles, "true_profiles")
    pred_mat = _as_2d_finite(pred_profiles, "pred_profiles")
    if true_mat.shape != pred_mat.shape:
        raise ValueError("true_profiles and pred_profiles must have identical shapes")
    n_perts, n_genes = true_mat.shape
    if ctrl_arr.shape != (n_genes,):
        raise ValueError("ctrl_mean length must match the gene axis")
    if n_perts < 2:
        raise ValueError("evaluation requires at least 2 perturbations")

    de_list = list(de_indices)
    if len(de_list) != n_perts:
        raise ValueError("de_indices must provide one index list per perturbation")

    p_deltas: list[float] = []
    all_pearsons: list[float] = []
    maes: list[float] = []
    for i in range(n_perts):
        p_deltas.append(
            delta_pearson_topk(
                ctrl_arr,
                true_mat[i],
                pred_mat[i],
                de_list[i],
                on_constant=on_constant_pred_delta,
            )
        )
        all_pearsons.append(
            all_gene_pearson(
                true_mat[i],
                pred_mat[i],
                on_constant=on_constant_pred_delta,
            )
        )
        maes.append(mae(true_mat[i], pred_mat[i]))

    pds_val = pds(true_mat, pred_mat, ctrl=ctrl_arr)

    des_val: float | None = None
    if des_status == "enabled":
        if true_de_sets is None or pred_de_sets is None:
            raise ValueError("true_de_sets and pred_de_sets are required when des_status='enabled'")
        true_sets = list(true_de_sets)
        pred_sets = list(pred_de_sets)
        if len(true_sets) != n_perts or len(pred_sets) != n_perts:
            raise ValueError("DE sets must provide one set per perturbation")
        des_val = float(
            np.mean([des(t_set, p_set) for t_set, p_set in zip(true_sets, pred_sets, strict=True)])
        )
    elif des_status != "deferred":
        raise ValueError("des_status must be 'enabled' or 'deferred'")

    return ProfileAggregateMetrics(
        p_delta_top20=float(np.mean(p_deltas)),
        all_gene_pearson=float(np.mean(all_pearsons)),
        mae=float(np.mean(maes)),
        pds=pds_val,
        des=des_val,
        des_status=des_status,
    )


def macro_average_datasets(
    per_dataset: Mapping[str, ProfileAggregateMetrics],
) -> ProfileAggregateMetrics:
    """Macro-average dataset-level aggregates uniformly across cell lines/datasets."""
    if not isinstance(per_dataset, Mapping) or not per_dataset:
        raise ValueError("per_dataset must be a non-empty mapping")
    values = list(per_dataset.values())
    if any(not isinstance(item, ProfileAggregateMetrics) for item in values):
        raise TypeError("per_dataset values must be ProfileAggregateMetrics")
    statuses = {item.des_status for item in values}
    if len(statuses) != 1:
        raise ValueError("cannot macro-average datasets with mixed des_status values")
    des_status = next(iter(statuses))
    des_avg: float | None = None
    if des_status == "enabled":
        des_avg = float(np.mean([item.des for item in values if item.des is not None]))
    return ProfileAggregateMetrics(
        p_delta_top20=float(np.mean([item.p_delta_top20 for item in values])),
        all_gene_pearson=float(np.mean([item.all_gene_pearson for item in values])),
        mae=float(np.mean([item.mae for item in values])),
        pds=float(np.mean([item.pds for item in values])),
        des=des_avg,
        des_status=des_status,
    )


def _check_real_finite(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.floating, np.integer)):
        raise TypeError(f"{name} must be a real number")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"{name} must be finite")
    return parsed


def _as_finite_float_array(value: object, name: str) -> np.ndarray:
    if isinstance(value, (str, bytes, Mapping)):
        raise TypeError(f"{name} must be convertible to a numeric array")
    try:
        if isinstance(value, np.ndarray):
            raw = value
        elif isinstance(value, Iterable):
            items = [
                list(row)
                if isinstance(row, Iterable) and not isinstance(row, (str, bytes, Mapping, np.ndarray))
                else row
                for row in value
            ]
            raw = np.asarray(items)
        else:
            raw = np.asarray(value)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"{name} must be convertible to a numeric array") from exc
    if raw.size == 0:
        raise ValueError(f"{name} must not be empty")
    if raw.dtype == np.bool_ or not (
        np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
    ):
        raise TypeError(f"{name} must contain real numbers")
    arr = raw.astype(np.float64, copy=False)
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains non-finite values (NaN or Inf)")
    return arr


def _as_1d_finite(value: object, name: str) -> np.ndarray:
    arr = _as_finite_float_array(value, name)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be a 1-D array")
    return arr


def _as_2d_finite(value: object, name: str) -> np.ndarray:
    arr = _as_finite_float_array(value, name)
    if arr.ndim != 2:
        raise ValueError(f"{name} must be a 2-D array")
    return arr


def _validate_de_indices(de_idx: object, n_genes: int) -> np.ndarray:
    try:
        raw = np.asarray(de_idx)
    except (TypeError, ValueError) as exc:
        raise TypeError("de_idx must be an integer sequence") from exc
    if raw.ndim != 1:
        raise ValueError("de_idx must be a 1-D sequence of gene indices")
    if raw.dtype == np.bool_ or not np.issubdtype(raw.dtype, np.integer):
        raise TypeError("de_idx must contain integer indices")
    idx = raw.astype(np.int64, copy=False)
    if idx.size < 2:
        raise ValueError("de_idx must contain at least 2 gene indices")
    if idx.size > n_genes:
        raise ValueError(f"de_idx length ({idx.size}) exceeds gene count ({n_genes})")
    if int(idx.min()) < 0 or int(idx.max()) >= n_genes:
        raise ValueError("de_idx contains out-of-range gene indices")
    if np.unique(idx).size != idx.size:
        raise ValueError("de_idx must not contain duplicate gene indices")
    return idx


def _is_constant(arr: np.ndarray) -> bool:
    return bool(np.ptp(arr) == 0.0)


def _safe_pearson(x: np.ndarray, y: np.ndarray) -> float:
    val = float(pearsonr(x, y).statistic)
    if not math.isfinite(val):
        raise ValueError("Pearson correlation produced a non-finite value")
    return max(-1.0, min(1.0, val))


__all__ = [
    "DESStatus",
    "ProfileAggregateMetrics",
    "all_gene_pearson",
    "compute_baseline_improvements",
    "delta_pearson_topk",
    "des",
    "evaluate_profile_predictions",
    "improvement_over_baseline",
    "macro_average_datasets",
    "mae",
    "pds",
    "pds_per_perturbation",
    "select_de_genes",
]
