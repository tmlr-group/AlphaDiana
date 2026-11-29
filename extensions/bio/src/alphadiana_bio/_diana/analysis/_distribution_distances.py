"""Distances over feature-wise distributions of observed groups."""

import math
from collections.abc import Iterator

import numpy as np
from numba import jit, prange

from alphadiana.analysis._cell_pair_metric import _EUCLIDEAN, _pair_kernel

# Numerical kernels adapted from pertpy at 9829c1a284c7bd2e9e5706fd4a743f46f45fb875.
# MIT, see third_party/pertpy-LICENSE.txt.


@jit(nopython=True, parallel=True, cache=True)
def _ks_statistics(
    X: np.ndarray, Y: np.ndarray, cdf_x: np.ndarray, cdf_y: np.ndarray
) -> np.ndarray:
    """Two-sided two-sample Kolmogorov-Smirnov statistic of every column, as computed by :func:`scipy.stats.ks_2samp`.

    `cdf_x` and `cdf_y` hold the values the empirical CDFs of `X` and `Y` can take.
    """
    n_x, n_y = X.shape[0], Y.shape[0]
    stats = np.empty(X.shape[1], dtype=cdf_x.dtype)
    for k in prange(X.shape[1]):
        x = np.sort(X[:, k])
        y = np.sort(Y[:, k])
        if np.isnan(x[-1]) or np.isnan(y[-1]):
            stats[k] = np.nan
            continue
        i = j = 0
        d_min = d_max = cdf_x[0] - cdf_y[0]
        while i < n_x or j < n_y:
            value = x[i] if j == n_y or (i < n_x and x[i] <= y[j]) else y[j]
            while i < n_x and x[i] <= value:
                i += 1
            while j < n_y and y[j] <= value:
                j += 1
            diff = cdf_x[i] - cdf_y[j]
            d_min = min(d_min, diff)
            d_max = max(d_max, diff)
        d_min = min(max(-d_min, 0), 1)
        stats[k] = max(d_max, d_min)
    return stats


@jit(nopython=True, cache=True)
def _nb_size_mle(counts: np.ndarray) -> float:
    """Maximum likelihood size of a negative binomial fitted to `counts`, NaN if they are not overdispersed."""
    n = counts.size
    mean = counts.mean()
    var = ((counts - mean) ** 2).mean()
    if var <= mean:
        return np.nan
    n_above = n - np.cumsum(np.bincount(counts))
    lower, upper = -np.inf, np.inf
    log_size = np.log(mean**2 / (var - mean))
    for _ in range(100):
        size = np.exp(log_size)
        score = -n * np.log1p(mean / size)
        slope = n * mean / (size + mean)
        for j in range(n_above.size):
            inverse = 1.0 / (size + j)
            score += n_above[j] * inverse
            slope -= n_above[j] * size * inverse * inverse
        if score > 0:
            lower = log_size
        else:
            upper = log_size
        step = log_size - score / slope
        if not (lower < step < upper and abs(step - log_size) < 1):
            step = (
                (lower + upper) / 2
                if np.isfinite(lower + upper)
                else log_size + (1.0 if score > 0 else -1.0)
            )
        if abs(step - log_size) < 1e-12:
            return np.exp(step)
        log_size = step
    return np.exp(log_size)


@jit(nopython=True, parallel=True, cache=True)
def _nb_log_likelihoods(X: np.ndarray, Y: np.ndarray, epsilon: float) -> np.ndarray:
    """Mean log-likelihood of every column of `Y` under a negative binomial fitted to the same column of `X`.

    NaN for the columns of `X` that are not overdispersed.
    """
    log_likelihoods = np.empty(X.shape[1])
    for k in prange(X.shape[1]):
        counts = np.empty(X.shape[0], dtype=np.int64)
        for i in range(X.shape[0]):
            counts[i] = round(X[i, k])
        mean = counts.mean()
        size = _nb_size_mle(counts)
        log_size_mean = np.log(size + mean + epsilon)
        total = 0.0
        for y in Y[:, k]:
            total += (
                size * (np.log(size + epsilon) - log_size_mean)
                + y * (np.log(mean + epsilon) - log_size_mean)
                + math.lgamma(y + size)
                - math.lgamma(size)
                - math.lgamma(y + 1)
            )
        log_likelihoods[k] = total / Y.shape[0]
    return log_likelihoods


def _column_block_width(*arrays: np.ndarray) -> int:
    """Number of columns whose block over the longest of `arrays` stays within a few million elements."""
    return max(1, 2**22 // max(len(array) for array in arrays))


def _column_blocks(
    X: np.ndarray, width: int, dtype: np.dtype | None = None
) -> Iterator[np.ndarray]:
    """Column-major copies of `width` columns of `X` at a time, so every column is reduced with pairwise summation."""
    for start in range(0, X.shape[1], width):
        yield np.asfortranarray(X[:, start : start + width], dtype=dtype)


def _column_moments(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of every column of `X`."""
    if X.shape[1] == 0:
        return np.empty(0), np.empty(0)
    means, stds = zip(
        *(
            (block.mean(axis=0), block.std(axis=0))
            for block in _column_blocks(X, _column_block_width(X))
        ),
        strict=True,
    )
    return np.concatenate(means), np.concatenate(stds)


@jit(nopython=True, parallel=True, cache=True, fastmath=True)
def _exponential_kernel_sums(
    points: np.ndarray, grid: np.ndarray, bandwidth: float
) -> np.ndarray:
    """Sum of the exponential kernel between every row of `grid` and all rows of `points`."""
    sums = np.empty(grid.shape[0])
    for g in prange(grid.shape[0]):
        total = 0.0
        for i in range(points.shape[0]):
            total += np.exp(-_pair_kernel(grid[g], points[i], _EUCLIDEAN, 0.0, 0.0) / bandwidth)
        sums[g] = total
    return sums


def symmetric_kl(X: np.ndarray, Y: np.ndarray, epsilon=1e-8, **kwargs) -> float:
    (x_means, x_stds), (y_means, y_stds) = _column_moments(X), _column_moments(Y)
    kl_all = []
    for x_mean, x_std, y_mean, y_std in zip(
        x_means, x_stds + epsilon, y_means, y_stds + epsilon, strict=True
    ):
        kl = (
            np.log(y_std / x_std)
            + (x_std**2 + (x_mean - y_mean) ** 2) / (2 * y_std**2)
            - 1 / 2
        )
        klr = (
            np.log(x_std / y_std)
            + (y_std**2 + (y_mean - x_mean) ** 2) / (2 * x_std**2)
            - 1 / 2
        )
        kl_all.append(kl + klr)
    return sum(kl_all) / len(kl_all)


def welch_distance(X: np.ndarray, Y: np.ndarray, epsilon=1e-8, **kwargs) -> float:
    t_test_all = []
    n1 = X.shape[0]
    n2 = Y.shape[0]
    (x_means, x_stds), (y_means, y_stds) = _column_moments(X), _column_moments(Y)
    for m1, s1, m2, s2 in zip(x_means, x_stds, y_means, y_stds, strict=True):
        v1 = s1**2 * n1 / (n1 - 1) + epsilon
        v2 = s2**2 * n2 / (n2 - 1) + epsilon
        vn1 = v1 / n1
        vn2 = v2 / n2
        t = (m1 - m2) / np.sqrt(vn1 + vn2)
        t_test_all.append(abs(t))
    return sum(t_test_all) / len(t_test_all)


def ks_distance(X: np.ndarray, Y: np.ndarray, **kwargs) -> float:
    dtype = np.result_type(X, Y)
    if not np.issubdtype(dtype, np.floating):
        dtype = np.dtype(np.float64)
    cdf_x, cdf_y = (
        np.linspace(0, 1, X.shape[0] + 1, dtype=dtype),
        np.linspace(0, 1, Y.shape[0] + 1, dtype=dtype),
    )
    width = _column_block_width(X, Y)
    stats = [
        np.abs(_ks_statistics(block_x, block_y, cdf_x, cdf_y)).tolist()
        for block_x, block_y in zip(
            _column_blocks(X, width, dtype),
            _column_blocks(Y, width, dtype),
            strict=True,
        )
    ]
    return sum(sum(block) for block in stats) / X.shape[1]


def negative_binomial_nll(
    X: np.ndarray, Y: np.ndarray, epsilon=1e-8, **kwargs
) -> float:
    def _is_count_matrix(matrix, tolerance=1e-6):
        return bool(
            (
                matrix.dtype.kind in "iu"
                or np.all(np.abs(matrix - np.round(matrix)) < tolerance)
            )
            and not (matrix < 0).any()
        )

    if not _is_count_matrix(matrix=X) or not _is_count_matrix(matrix=Y):
        raise ValueError("NBLL distance only works for raw counts.")

    nlls = _nb_log_likelihoods(X, Y, epsilon)
    unexpressed = ~X.any(axis=0)
    nlls[unexpressed] = np.where(Y[:, unexpressed].mean(axis=0) < 10, 0.0, np.nan)

    genes_skipped = np.count_nonzero(np.isnan(nlls))
    if genes_skipped > X.shape[1] / 2:
        raise AttributeError(
            f"{genes_skipped} genes could not be fit, which is over half."
        )

    return -np.nanmean(nlls)


def _mean_var(x, log: bool = False):
    mean = np.mean(x, axis=0)
    var = np.var(x, axis=0)
    positive = mean > 0
    mean = mean[positive]
    var = var[positive]
    if log:
        mean = np.log(mean)
        var = np.log(var)
    return mean, var


def _prep_kde_data(x, y):
    return np.concatenate([x.reshape(-1, 1), y.reshape(-1, 1)], axis=1)


def _grid_points(d, n_points=100):
    # Make grid, add 1 bin on lower/upper end to get final n_points
    d_min = d.min()
    d_max = d.max()
    # Compute bin size
    d_bin = (d_max - d_min) / (n_points - 2)
    d_min = d_min - d_bin
    d_max = d_max + d_bin
    return np.arange(start=d_min + 0.5 * d_bin, stop=d_max, step=d_bin)


def _kde(points: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Density at `grid` of the 2D exponential kernel density estimate of `points` with Silverman's bandwidth.

    Matches :class:`~sklearn.neighbors.KernelDensity` with `bandwidth="silverman"` and `kernel="exponential"`.
    """
    n_points = len(points)
    bandwidth = n_points ** (-1 / 6)
    sums = _exponential_kernel_sums(
        np.asarray(points, dtype=np.float64),
        np.asarray(grid, dtype=np.float64),
        bandwidth,
    )
    return sums / (2 * np.pi * bandwidth**2 * n_points)


def mean_variance_distance(X: np.ndarray, Y: np.ndarray, **kwargs) -> float:
    """Difference of mean-var distributions in 2 matrices.

    Args:
        X: Normalized and log transformed cells x genes count matrix.
        Y: Normalized and log transformed cells x genes count matrix.
        kwargs: Passed to the metrics function.
    """
    mean_x, var_x = _mean_var(X, log=True)
    mean_y, var_y = _mean_var(Y, log=True)

    x = _prep_kde_data(mean_x, var_x)
    y = _prep_kde_data(mean_y, var_y)

    # Gridpoints to eval KDE on
    mean_grid = _grid_points(np.concatenate([mean_x, mean_y]))
    var_grid = _grid_points(np.concatenate([var_x, var_y]))
    grid = np.array(np.meshgrid(mean_grid, var_grid)).T.reshape(-1, 2)

    return ((_kde(x, grid) - _kde(y, grid)) ** 2).mean()


DISTANCES = {
    "sym_kldiv": symmetric_kl,
    "t_test": welch_distance,
    "ks_test": ks_distance,
    "nb_ll": negative_binomial_nll,
    "mean_var_distribution": mean_variance_distance,
}
