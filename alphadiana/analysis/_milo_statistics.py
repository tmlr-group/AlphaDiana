"""Normalization and likelihood calculations for Milo neighborhood counts."""

import numpy as np
from scipy.linalg import null_space, solve
from scipy.stats import chi2, rankdata

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _weighted_bh(pvalues: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Density-weighted Benjamini-Hochberg adjustment (Cydar/Milo style).

    NaN p-values are passed through; infinite weights are treated as zero.
    """
    pvalues = np.asarray(pvalues, dtype=float)
    weights = np.asarray(weights, dtype=float)
    weights = np.where(np.isinf(weights), 0.0, weights)
    out = np.full_like(pvalues, np.nan)
    keep = ~np.isnan(pvalues)
    if not keep.any():
        return out
    p = pvalues[keep]
    w = weights[keep]
    o = np.argsort(p)
    p_sorted = p[o]
    w_sorted = w[o]
    adj_rev = (w.sum() * p_sorted / np.cumsum(w_sorted))[::-1]
    adj = np.minimum.accumulate(adj_rev)[::-1]
    adj = np.minimum(adj, 1.0)
    final = np.empty_like(p)
    final[o] = adj
    out[keep] = final
    return out


def _tmm_factors(
    counts: np.ndarray,
    lib_size: np.ndarray,
    *,
    log_ratio_trim: float = 0.3,
    sum_trim: float = 0.05,
) -> np.ndarray:
    """TMM normalisation factors of a features x samples count matrix, ported from ``calcNormFactors`` of edgeR."""
    counts = np.asarray(counts, dtype=float)
    counts = counts[(counts > 0).any(axis=1)]
    lib_size = np.asarray(lib_size, dtype=float)
    n_samples = counts.shape[1]
    if counts.shape[0] == 0 or n_samples == 1:
        return np.ones(n_samples)

    upper_quartiles = np.quantile(counts, 0.75, axis=0) / lib_size
    if np.median(upper_quartiles) < 1e-20:
        ref = int(np.argmax(np.sqrt(counts).sum(axis=0)))
    else:
        ref = int(np.argmin(np.abs(upper_quartiles - upper_quartiles.mean())))

    factors = np.ones(n_samples)
    for i in range(n_samples):
        with np.errstate(divide="ignore", invalid="ignore"):
            obs, reference = counts[:, i] / lib_size[i], counts[:, ref] / lib_size[ref]
            log_ratio = np.log2(obs / reference)
            abs_expr = (np.log2(obs) + np.log2(reference)) / 2
            variance = (lib_size[i] - counts[:, i]) / lib_size[i] / counts[:, i]
            variance += (
                (lib_size[ref] - counts[:, ref]) / lib_size[ref] / counts[:, ref]
            )
        finite = np.isfinite(log_ratio) & np.isfinite(abs_expr)
        log_ratio, abs_expr, variance = (
            log_ratio[finite],
            abs_expr[finite],
            variance[finite],
        )
        if log_ratio.size == 0 or np.max(np.abs(log_ratio)) < 1e-6:
            continue
        n = log_ratio.size
        lo_ratio, lo_expr = np.floor(n * log_ratio_trim) + 1, np.floor(n * sum_trim) + 1
        rank_ratio, rank_expr = rankdata(log_ratio), rankdata(abs_expr)
        keep = (rank_ratio >= lo_ratio) & (rank_ratio <= n + 1 - lo_ratio)
        keep &= (rank_expr >= lo_expr) & (rank_expr <= n + 1 - lo_expr)
        with np.errstate(invalid="ignore"):
            log_factor = np.sum(log_ratio[keep] / variance[keep]) / np.sum(
                1 / variance[keep]
            )
        factors[i] = 2 ** np.nan_to_num(log_factor)
    return factors / np.exp(np.mean(np.log(factors)))


def _nb_irls(
    counts: np.ndarray,
    size_factors: np.ndarray,
    design: np.ndarray,
    dispersions: np.ndarray,
    *,
    min_mu: float = 1e-6,
    beta_tol: float = 1e-8,
    max_beta: float = 30,
    maxiter: int = 250,
) -> tuple[np.ndarray, np.ndarray]:
    """Coefficients and unthresholded means of the ``irls_solver`` fits of pydeseq2 to every row of ``counts``, iterated jointly.

    Rows on which the iterations diverge are refit by ``irls_solver`` itself, which hands them over to L-BFGS-B.
    """
    from pydeseq2.distributions import nb_nll
    from pydeseq2.glm import irls_solver

    n_rows, n_coefs = counts.shape[0], design.shape[1]
    if np.linalg.matrix_rank(design) == n_coefs:
        q, r = np.linalg.qr(design)
        beta = solve(r, q.T @ np.log(counts / size_factors + 0.1).T).T
    else:
        beta = np.zeros((n_rows, n_coefs))
        beta[:, 0] = np.log(counts / size_factors).mean(axis=1)
    mu = np.maximum(size_factors * np.exp(beta @ design.T), min_mu)
    deviance = np.full(n_rows, 1000.0)
    ridge = np.diag(np.repeat(1e-6, n_coefs))
    active = np.arange(n_rows)
    diverged = np.zeros(n_rows, dtype=bool)
    for iteration in range(1, maxiter + 1):
        if active.size == 0:
            break
        y, m, dispersion = counts[active], mu[active], dispersions[active]
        weights = m / (1.0 + m * dispersion[:, None])
        z = np.log(m / size_factors) + (y - m) / m
        hessian = (design.T * weights[:, None, :]) @ design + ridge
        beta_hat = solve(hessian, ((weights * z) @ design)[..., None], assume_a="pos")[
            ..., 0
        ]
        diverging = (np.abs(beta_hat) > max_beta).any(axis=1) | (iteration >= maxiter)
        diverged[active[diverging]] = True
        active, beta_hat, dispersion = (
            active[~diverging],
            beta_hat[~diverging],
            dispersion[~diverging],
        )
        beta[active] = beta_hat
        mu[active] = np.maximum(size_factors * np.exp(beta_hat @ design.T), min_mu)
        previous = deviance[active]
        deviance[active] = -2 * nb_nll(counts[active].T, mu[active].T, dispersion)
        active = active[
            np.abs(deviance[active] - previous) / (np.abs(deviance[active]) + 0.1)
            > beta_tol
        ]
    mu = size_factors * np.exp(beta @ design.T)
    for row in np.flatnonzero(diverged):
        beta[row], mu[row], *_ = irls_solver(
            counts[row], size_factors, design, dispersions[row], min_mu=min_mu
        )
    return beta, mu


def _nb_lrt(
    counts: np.ndarray,
    lib_size: np.ndarray,
    design: np.ndarray,
    contrast: np.ndarray,
    dispersions: np.ndarray,
    *,
    prior_count: float = 0.125,
) -> tuple[np.ndarray, np.ndarray]:
    """Log2 fold change of ``contrast`` and its negative binomial likelihood ratio test p-value for every neighbourhood.

    Like the test of edgeR in R Milo and unlike a Wald test, a likelihood ratio test keeps its power in neighbourhoods that a group barely populates.
    The fits therefore drop the floor of 0.5 that pydeseq2 puts on fitted means, which would cap the fold change in exactly those neighbourhoods.
    As in edgeR, the fold change comes from a refit with ``prior_count`` added in proportion to the library sizes, which keeps it finite when a group has no cells.
    """
    from pydeseq2.distributions import nb_nll

    reduced = design @ null_space(contrast[None, :])
    prior = prior_count * lib_size / lib_size.mean()
    _, mu_full = _nb_irls(counts, lib_size, design, dispersions)
    _, mu_reduced = _nb_irls(counts, lib_size, reduced, dispersions)
    statistic = 2 * (
        nb_nll(counts.T, mu_reduced.T, dispersions)
        - nb_nll(counts.T, mu_full.T, dispersions)
    )
    shrunk, _ = _nb_irls(counts + prior, lib_size + 2 * prior, design, dispersions)
    return shrunk @ contrast / np.log(2), chi2.sf(np.maximum(statistic, 0), df=1)


def log_cpm(counts: np.ndarray) -> np.ndarray:
    """Log2 of the mean counts per million of every neighbourhood across samples."""
    library_size = counts.sum(axis=0)
    return np.log2(
        np.mean(counts / np.where(library_size > 0, library_size, 1), axis=1) * 1e6
        + 1e-12
    )
