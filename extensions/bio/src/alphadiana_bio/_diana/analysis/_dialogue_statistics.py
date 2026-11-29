"""Numerical kernels for DIALOGUE program discovery and refinement."""

from __future__ import annotations

from functools import singledispatch

import numpy as np
import pandas as pd
from numba import njit, prange
from scipy import sparse as sp
from scipy import stats
from scipy.linalg import svd
from scipy.optimize import nnls
from statsmodels.stats.multitest import multipletests

from alphadiana.analysis._random_intercept import (
    _limit_threads,
    _random_intercept_predictor_fits,
)

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


@singledispatch
def _column_anova(matrix, groups: np.ndarray) -> np.ndarray:
    """One-way ANOVA p-value for each column of ``matrix``, grouping rows by ``groups``.

    Dispatches on dense ``np.ndarray`` and ``scipy.sparse`` matrices.
    """
    raise NotImplementedError(f"Unsupported matrix type: {type(matrix)!r}")


@_column_anova.register(np.ndarray)
def _column_anova_dense(matrix: np.ndarray, groups: np.ndarray) -> np.ndarray:
    groups = np.asarray(groups)
    unique = np.unique(groups)
    n_features = matrix.shape[1]
    pvals = np.ones(n_features, dtype=np.float64)
    for j in range(n_features):
        samples = [matrix[groups == g, j] for g in unique]
        if any(s.size < 1 for s in samples) or len(samples) < 2:
            continue
        _, p = stats.f_oneway(*samples)
        pvals[j] = p if np.isfinite(p) else 1.0
    return pvals


@_column_anova.register(sp.spmatrix)
@_column_anova.register(sp.sparray)
def _column_anova_sparse(
    matrix: sp.spmatrix | sp.sparray, groups: np.ndarray
) -> np.ndarray:
    return _column_anova_dense(matrix.toarray(), np.asarray(groups))


def _anova_filter_features(
    matrix: np.ndarray | sp.spmatrix,
    groups: np.ndarray,
    *,
    alpha: float = 0.05,
) -> np.ndarray:
    """Boolean mask of columns with one-way ANOVA p < ``alpha`` after BH adjustment."""
    raw = _column_anova(matrix, np.asarray(groups))
    if raw.size == 0:
        return np.zeros(0, dtype=bool)
    adjusted = multipletests(raw, method="fdr_bh")[1]
    return adjusted < alpha


def _center_scale_winsorize(matrix: np.ndarray, *, cap: float = 0.01) -> np.ndarray:
    """Column-wise center + unit-variance scaling, then clip to inner ``[cap, 1-cap]`` quantiles.

    Matches R's ``center.matrix`` + ``cap.mat``.
    """
    arr = np.asarray(matrix, dtype=np.float64)
    mean = arr.mean(axis=0, keepdims=True)
    std = arr.std(axis=0, ddof=1, keepdims=True)
    std = np.where(std > 0, std, 1.0)
    scaled = (arr - mean) / std
    if cap > 0:
        lo = np.quantile(scaled, cap, axis=0, keepdims=True)
        hi = np.quantile(scaled, 1.0 - cap, axis=0, keepdims=True)
        scaled = np.clip(scaled, lo, hi)
    return scaled


@njit(cache=True)
def _soft_threshold_unit(vector: np.ndarray, bound: float) -> np.ndarray:
    """Soft-threshold ``vector`` to unit L2 norm and L1 norm at most ``bound``, PMA's ``BinarySearch`` followed by ``soft``."""
    norm = np.sqrt(np.sum(vector**2))
    if norm == 0.0:
        norm = 0.05
    lam = 0.0
    if norm != 0.0 and np.sum(np.abs(vector / norm)) > bound:
        lam1, lam2 = 0.0, np.max(np.abs(vector)) - 1e-5
        for _ in range(150):
            soft = np.sign(vector) * np.maximum(
                np.abs(vector) - 0.5 * (lam1 + lam2), 0.0
            )
            soft_norm = np.sqrt(np.sum(soft**2))
            if soft_norm == 0.0:
                soft_norm = 0.05
            if np.sum(np.abs(soft / soft_norm)) < bound:
                lam2 = 0.5 * (lam1 + lam2)
            else:
                lam1 = 0.5 * (lam1 + lam2)
            if lam2 - lam1 < 1e-6:
                break
        lam = 0.5 * (lam1 + lam2)
    soft = np.sign(vector) * np.maximum(np.abs(vector) - lam, 0.0)
    soft_norm = np.sqrt(np.sum(soft**2))
    if soft_norm == 0.0:
        soft_norm = 0.05
    return soft / soft_norm


@njit(cache=True)
def _multicca_iterate(
    cross: np.ndarray, inits: np.ndarray, penalties: np.ndarray, n_iter: int
) -> np.ndarray:
    """PMA's ``MultiCCA`` iterations for standardized data sets given their cross-products ``cross[i, j] = X_i' X_j`` and SVD initializations.

    Data sets are zero-padded to a common number of features, which leaves every update unchanged.
    """
    n_sets, _, p_max, _ = cross.shape
    n_components = inits.shape[2]
    final = np.zeros((n_sets, p_max, n_components))
    for comp in range(n_components):
        ws = np.zeros((n_sets, p_max))
        for i in range(n_sets):
            ws[i] = inits[i, :, comp]
        crit_old, crit, iteration = -10.0, -20.0, 0
        while (
            iteration < n_iter
            and abs(crit_old - crit) / abs(crit_old) > 0.001
            and crit_old != 0.0
        ):
            crit_old = crit
            crit = 0.0
            for ii in range(1, n_sets):
                for jj in range(ii):
                    crit += ws[ii] @ (cross[ii, jj] @ ws[jj])
            iteration += 1
            for idx in range(n_sets):
                total = np.zeros(p_max)
                for jj in range(n_sets):
                    if jj == idx:
                        continue
                    projected = final[idx].T @ (cross[idx, jj] @ final[jj])
                    diagonal = np.zeros(n_components)
                    for k in range(n_components):
                        diagonal[k] = projected[k, k]
                    total += cross[idx, jj] @ ws[jj] - final[idx] @ (
                        diagonal * (final[jj].T @ ws[jj])
                    )
                ws[idx] = _soft_threshold_unit(total, penalties[idx])
        for i in range(n_sets):
            final[i, :, comp] = ws[i]
    return final


def _multicca(
    matrices: list[np.ndarray], penalties: np.ndarray, *, n_components: int, n_iter: int
) -> list[np.ndarray]:
    """Sparse multiple CCA by penalized matrix decomposition, PMA's ``MultiCCA(type = "standard", standardize = TRUE)``.

    Returns one ``features x n_components`` weight matrix per data set.
    """
    standardized = []
    for matrix in matrices:
        centered = np.asarray(matrix, dtype=np.float64) - np.mean(matrix, axis=0)
        std = centered.std(axis=0, ddof=1)
        standardized.append(centered / np.where(std > 0, std, 1.0))
    sizes = [m.shape[1] for m in standardized]
    p_max = max(sizes)
    cross = np.zeros((len(matrices), len(matrices), p_max, p_max))
    inits = np.zeros((len(matrices), p_max, n_components))
    for i, a in enumerate(standardized):
        inits[i, : sizes[i]] = svd(a)[2][:n_components].T
        for j, b in enumerate(standardized):
            cross[i, j, : sizes[i], : sizes[j]] = a.T @ b
    final = _multicca_iterate(
        cross, inits, np.asarray(penalties, dtype=np.float64), n_iter
    )
    return [final[i, : sizes[i]] for i in range(len(matrices))]


def _residualize(values: np.ndarray, covariates: np.ndarray) -> np.ndarray:
    """OLS residuals of ``values`` regressed on ``covariates``.

    ``values`` is ``[n_obs, n_targets]``, ``covariates`` is ``[n_obs, n_covar]``.
    An intercept column is added automatically.
    """
    values = np.asarray(values, dtype=np.float64)
    if values.ndim == 1:
        values = values[:, None]
    covariates = np.asarray(covariates, dtype=np.float64)
    if covariates.ndim == 1:
        covariates = covariates[:, None]
    n = values.shape[0]
    if covariates.shape[0] != n:
        raise ValueError("values and covariates must share the first dimension")
    design = np.column_stack([np.ones(n), covariates])
    beta, *_ = np.linalg.lstsq(design, values, rcond=None)
    return values - design @ beta


@njit(parallel=True, cache=True)
def _rank_columns(x: np.ndarray) -> np.ndarray:
    """Average ranks within each column of ``x``, keeping NaNs like :meth:`pandas.DataFrame.rank`."""
    n_rows, n_cols = x.shape
    ranks = np.empty((n_rows, n_cols))
    for j in prange(n_cols):
        col = x[:, j].copy()
        order = np.argsort(col, kind="mergesort")
        start = 0
        while start < n_rows and not np.isnan(col[order[start]]):
            end = start + 1
            while end < n_rows and col[order[end]] == col[order[start]]:
                end += 1
            for k in range(start, end):
                ranks[order[k], j] = (start + end + 1) / 2
            start = end
        for k in range(start, n_rows):
            ranks[order[k], j] = np.nan
    return ranks


def _partial_spearman(
    X: np.ndarray, Y: np.ndarray, Z: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Partial Spearman correlation of every column of ``X`` against every column of ``Y``, controlling for ``Z``.

    Returns ``(R, P)`` arrays of shape ``[X_cols, Y_cols]`` with the t-test p-values of ``ppcor::pcor.test``, as used by R's ``pcor.mat``.
    """
    X = np.asarray(X, dtype=np.float64)
    Y = np.asarray(Y, dtype=np.float64)
    Z = np.asarray(Z, dtype=np.float64)
    if Z.ndim == 1:
        Z = Z[:, None]
    n = Y.shape[0]
    if X.shape[0] != n or Z.shape[0] != n:
        raise ValueError("X, Y and Z must have the same number of rows")
    design = np.column_stack([np.ones(n), _rank_columns(np.ascontiguousarray(Z))])

    def residual_standardized(values: np.ndarray) -> np.ndarray:
        ranks = _rank_columns(np.ascontiguousarray(values))
        resid = ranks - design @ np.linalg.lstsq(design, ranks, rcond=None)[0]
        std = resid.std(0, ddof=1)
        return (resid - resid.mean(0)) / np.where(std > 0, std, 1.0)

    Xs = residual_standardized(X)
    Ys = residual_standardized(Y)
    df = max(n - 2 - Z.shape[1], 1)
    R = (Xs.T @ Ys) / (n - 1)
    t_stat = R * np.sqrt(df / np.clip(1 - R**2, 1e-30, None))
    return R, 2.0 * stats.t.sf(np.abs(t_stat), df=df)


def _pearson_columns(
    X: np.ndarray | sp.spmatrix | sp.sparray, Y: np.ndarray
) -> np.ndarray:
    """Pearson correlation of every column of ``X`` with every column of ``Y``, NaN for constant columns like R's ``cor``."""
    Y = np.asarray(Y, dtype=np.float64)
    n = Y.shape[0]
    Yc = Y - Y.mean(axis=0)
    if sp.issparse(X):
        mean_x = np.asarray(X.sum(axis=0, dtype=np.float64)).ravel() / n
        sum_sq = np.asarray(X.multiply(X).sum(axis=0, dtype=np.float64)).ravel()
        cross = np.asarray(X.T @ Yc, dtype=np.float64)
    else:
        Xd = np.asarray(X, dtype=np.float64)
        mean_x = Xd.mean(axis=0)
        sum_sq = np.einsum("ij,ij->j", Xd, Xd)
        cross = Xd.T @ Yc
    var_x = sum_sq - n * mean_x**2
    constant = var_x <= 1e-10 * np.maximum(sum_sq, np.finfo(np.float64).tiny)
    var_x = np.where(constant, 1.0, var_x)
    r = cross / np.sqrt(np.outer(var_x, np.einsum("ij,ij->j", Yc, Yc)))
    r[constant] = np.nan
    return r


def _top_correlated(
    values: np.ndarray, *, q: int, min_ci: float
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean masks of the top ``q`` positive and the top ``q`` negative values with magnitude at least ``min_ci``, like R's ``get.top.cor``.

    Ties at the ``q``-th value are kept, as in R.
    """
    values = np.asarray(values, dtype=np.float64)

    def top(signed: np.ndarray) -> np.ndarray:
        finite = signed[np.isfinite(signed)]
        if finite.size == 0:
            return np.zeros(signed.shape, dtype=bool)
        cutoff = min(np.sort(finite)[min(q, finite.size) - 1], -abs(min_ci))
        return np.isfinite(signed) & (signed <= cutoff)

    return top(-values), top(values)


def _ranksum_greater_pvalue(value: float, reference: np.ndarray) -> float:
    """One-sided Wilcoxon rank-sum p-value that ``value`` exceeds ``reference``, choosing the exact or normal approximation like R's ``wilcox.test``."""
    reference = reference[np.isfinite(reference)]
    if not np.isfinite(value) or reference.size == 0:
        return np.nan
    exact = (
        reference.size < 50
        and np.unique(np.append(reference, value)).size == reference.size + 1
    )
    result = stats.mannwhitneyu(
        [value],
        reference,
        alternative="greater",
        method="exact" if exact else "asymptotic",
    )
    return float(result.pvalue)


def _zscores_from_signed_pvalues(
    estimate: np.ndarray, pvalue: np.ndarray
) -> np.ndarray:
    """Signed log10-style z-scores: positive when estimate>0 & p small, negative when estimate<0 & p small.

    Matches R's ``get.cor.zscores`` after converting one-sided p-values.
    """
    estimate = np.asarray(estimate, dtype=np.float64)
    pvalue = np.asarray(pvalue, dtype=np.float64)
    pos = np.where(pvalue == 0, 0.0, pvalue)
    smallest = pos[pos > 0]
    floor = smallest.min() / 2.0 if smallest.size else 1e-300
    pvalue = np.where(pvalue > 0, pvalue, floor)
    pos_half = np.where(estimate > 0, pvalue / 2.0, 1.0 - pvalue / 2.0)
    neg_half = np.where(-estimate > 0, pvalue / 2.0, 1.0 - pvalue / 2.0)
    z = np.where(pos_half > 0.5, np.log10(neg_half), -np.log10(pos_half))
    return z


def _adjust_pvalues(pvalues: np.ndarray, method: str) -> np.ndarray:
    """Adjust p-values with ``method``, leaving NaN entries in place like R's ``p.adjust``."""
    out = np.full(pvalues.shape, np.nan)
    valid = np.isfinite(pvalues)
    if valid.any():
        out[valid] = multipletests(pvalues[valid], method=method)[1]
    return out


def _nnls(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Non-negative least squares solved on the Cholesky factor of the normal equations, which has the same minimizer as the full problem whenever ``X`` has full column rank."""
    gram = X.T @ X
    try:
        lower = np.linalg.cholesky(gram)
    except np.linalg.LinAlgError:
        return nnls(X, y)[0]
    return nnls(lower.T, np.linalg.solve(lower, X.T @ y))[0]


def _iterative_nnls(
    X: np.ndarray,
    y: np.ndarray,
    feature_rank: np.ndarray,
    *,
    correlation_threshold: float = 0.95,
    minimum_features: int = 5,
) -> np.ndarray:
    """Iterative non-negative least squares matching R's ``DLG.iterative.nnls``.

    Features are bucketed by their normalized rank (``feature_rank in [0, 1]``). Within each bucket
    (largest first, down to a third), fit NNLS on that subset, accumulate the fit, then repeat with
    the residuals as the new target. Stop early when the cumulative fit correlates with the original
    target above ``correlation_threshold``.
    """
    X = np.asarray(X, dtype=np.float64)
    y0 = np.asarray(y, dtype=np.float64).ravel()
    y = y0.copy()
    coef = np.zeros(X.shape[1], dtype=np.float64)
    feature_rank = np.asarray(feature_rank, dtype=np.float64)
    y_fit = np.zeros_like(y0)
    buckets = sorted({float(r) for r in feature_rank if r >= 1.0 / 3.0}, reverse=True)

    for bucket in buckets:
        mask = feature_rank == bucket
        if mask.sum() < minimum_features:
            continue
        x_sel = X[:, mask]
        x_coef = _nnls(x_sel, y)
        coef[mask] = x_coef
        fit = x_sel @ x_coef
        y_fit = y_fit + fit
        y = y - fit
        if (
            np.unique(y_fit).size > 10
            and np.corrcoef(y0, y_fit)[0, 1] > correlation_threshold
        ):
            return coef

    leftover = feature_rank < (buckets[-1] if buckets else 1.0)
    if leftover.sum() >= minimum_features:
        x_sel = X[:, leftover]
        coef[leftover] = _nnls(x_sel, y)
    return coef


def _hlm_pvalue_per_row(
    expression: np.ndarray | pd.DataFrame,
    score: np.ndarray,
    covariates: pd.DataFrame,
    sample_groups: np.ndarray,
) -> pd.DataFrame:
    """Hierarchical linear model per row: ``score ~ (1|sample) + x + covariates`` where ``x`` is each row of ``expression``.

    Fitted by REML with Satterthwaite t-tests, like ``lmerTest::lmer`` as DIALOGUE calls it.
    Returns a DataFrame with ``estimate``, ``std_error``, ``df`` and ``pvalue`` columns indexed like ``expression.index``.
    """
    if isinstance(expression, pd.DataFrame):
        gene_index = expression.index
        expression = expression.to_numpy()
    else:
        gene_index = pd.Index([f"gene_{i}" for i in range(expression.shape[0])])
    expression = np.asarray(expression, dtype=np.float64)
    score = np.asarray(score, dtype=np.float64)
    n = score.shape[0]
    if covariates.shape[0] != n:
        raise ValueError("covariates rows must match score length")
    labels, groups = np.unique(np.asarray(sample_groups), return_inverse=True)
    dummies = np.empty((n, 0))
    if covariates.shape[1]:
        covariates = covariates.apply(
            lambda col: (
                col.cat.remove_unused_categories()
                if isinstance(col.dtype, pd.CategoricalDtype)
                else col
            )
        )
        dummies = pd.get_dummies(
            covariates, drop_first=True, dtype=np.float64
        ).to_numpy(dtype=np.float64)
        dummies = dummies[:, np.ptp(dummies, axis=0) > 0]
    fixed = np.column_stack([np.ones(n), dummies, score])
    estimates = np.full(expression.shape[0], np.nan)
    std_errors = np.full(expression.shape[0], np.nan)
    dfs = np.full(expression.shape[0], np.nan)
    rows = ~np.isnan(expression).any(axis=1) & ~np.isnan(fixed).any()
    if rows.any():
        with _limit_threads(int(rows.sum())):
            estimates[rows], std_errors[rows], dfs[rows] = (
                _random_intercept_predictor_fits(
                    np.ascontiguousarray(expression[rows]),
                    fixed,
                    groups.astype(np.int64),
                    len(labels),
                )
            )
    pvalues = 2 * stats.t.sf(np.abs(estimates / std_errors), dfs)
    return pd.DataFrame(
        {"estimate": estimates, "std_error": std_errors, "df": dfs, "pvalue": pvalues},
        index=gene_index,
    )


@singledispatch
def _select_dense_gene_columns(X, var_names, gene_names: list[str]) -> np.ndarray:
    """Return the dense ``cells × len(gene_names)`` slice of ``X`` for the requested genes.

    Dispatches on dense ``np.ndarray`` and sparse ``scipy.sparse`` matrices so that a sparse adata never has to be densified beyond the candidate-gene subset (typically a few hundred columns).
    """
    raise NotImplementedError(f"Unsupported X type: {type(X)!r}")


@_select_dense_gene_columns.register(np.ndarray)
def _select_dense_gene_columns_dense(
    X: np.ndarray, var_names, gene_names: list[str]
) -> np.ndarray:
    lookup = {g: i for i, g in enumerate(var_names)}
    idx = np.array([lookup[g] for g in gene_names], dtype=np.int64)
    return np.asarray(X[:, idx], dtype=np.float64)


@_select_dense_gene_columns.register(sp.spmatrix)
@_select_dense_gene_columns.register(sp.sparray)
def _select_dense_gene_columns_sparse(
    X: sp.spmatrix | sp.sparray, var_names, gene_names: list[str]
) -> np.ndarray:
    lookup = {g: i for i, g in enumerate(var_names)}
    idx = np.array([lookup[g] for g in gene_names], dtype=np.int64)
    return np.asarray(X.tocsc()[:, idx].toarray(), dtype=np.float64)


def _zscore_columns(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float64)
    mean = arr.mean(axis=0, keepdims=True)
    std = arr.std(axis=0, ddof=1, keepdims=True)
    std = np.where(std > 0, std, 1.0)
    return (arr - mean) / std
