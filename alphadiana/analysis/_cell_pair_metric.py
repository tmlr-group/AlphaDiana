"""Cell-pair Euclidean reductions with pertpy's input precision."""

import warnings

import numpy as np
from numba import jit, prange
from sklearn.metrics import pairwise_distances

# Kernels adapted from pertpy revision 9829c1a284c7bd2e9e5706fd4a743f46f45fb875.
# MIT, see third_party/pertpy-LICENSE.txt.


_EUCLIDEAN, _RBF, _POLYNOMIAL = range(3)


@jit(nopython=True, cache=True)
def _pair_kernel(
    x: np.ndarray, y: np.ndarray, kernel: int, gamma: float, degree: float
) -> float:
    """Euclidean distance, rbf kernel or polynomial kernel without offset between two vectors."""
    total = 0.0
    if kernel == _POLYNOMIAL:
        for k in range(x.shape[0]):
            total += x[k] * y[k]
        return (gamma * total) ** degree
    for k in range(x.shape[0]):
        diff = x[k] - y[k]
        total += diff * diff
    return np.sqrt(total) if kernel == _EUCLIDEAN else np.exp(-gamma * total)


@jit(nopython=True, parallel=True, cache=True, fastmath=True)
def _pairwise_kernel_sum_within(
    X: np.ndarray, kernel: int = _EUCLIDEAN, gamma: float = 0.0, degree: float = 0.0
) -> float:
    """Sum of :func:`_pair_kernel` over all ordered pairs of rows of `X`, including every row with itself."""
    n_samples = X.shape[0]
    total = 0.0
    for i in prange((n_samples + 1) // 2):
        row_total = 0.0
        for j in range(i + 1, n_samples):
            row_total += _pair_kernel(X[i], X[j], kernel, gamma, degree)
        mirror = n_samples - 1 - i
        if mirror != i:
            for j in range(mirror + 1, n_samples):
                row_total += _pair_kernel(X[mirror], X[j], kernel, gamma, degree)
        total += row_total
    diagonal = 0.0
    for i in prange(n_samples):
        diagonal += _pair_kernel(X[i], X[i], kernel, gamma, degree)
    return 2 * total + diagonal


@jit(nopython=True, parallel=True, cache=True, fastmath=True)
def _pairwise_kernel_sum_between(
    X: np.ndarray,
    Y: np.ndarray,
    kernel: int = _EUCLIDEAN,
    gamma: float = 0.0,
    degree: float = 0.0,
) -> float:
    """Sum of :func:`_pair_kernel` over all pairs of a row of `X` and a row of `Y`."""
    total = 0.0
    for i in prange(X.shape[0]):
        for j in range(Y.shape[0]):
            total += _pair_kernel(X[i], Y[j], kernel, gamma, degree)
    return total


def mean_cell_distance(
    left, right=None, *, metric="euclidean", **kwargs
) -> float | np.floating:
    """Average distances over all ordered cell pairs, including self pairs."""
    if metric != "euclidean":
        return pairwise_distances(
            left, left if right is None else right, metric=metric, **kwargs
        ).mean()
    if kwargs:
        warnings.warn(
            "Extra options are unused for Euclidean distance", UserWarning, stacklevel=2
        )
    if right is None:
        return _pairwise_kernel_sum_within(left) / len(left) ** 2
    return _pairwise_kernel_sum_between(left, right) / (len(left) * len(right))


def mean_cell_kernel(
    left, right=None, *, kernel="linear", gamma=1.0, degree=2, **kwargs
):
    """Compute the mean kernel value without materializing a cell matrix."""
    # MMD is based in part on Transfer-Learning, see third_party/transferlearning-MMD-LICENSE.txt.
    left = np.asarray(left, dtype=np.float64)
    right = left if right is None else np.asarray(right, dtype=np.float64)
    within = right is left
    if kernel == "linear":
        return float(left.mean(axis=0) @ right.mean(axis=0))
    kernels = {"rbf": _RBF, "poly": _POLYNOMIAL}
    if kernel not in kernels:
        raise ValueError(f"Kernel {kernel} not recognized")
    if within:
        return (
            _pairwise_kernel_sum_within(left, kernels[kernel], gamma, degree)
            / len(left) ** 2
        )
    return _pairwise_kernel_sum_between(left, right, kernels[kernel], gamma, degree) / (
        len(left) * len(right)
    )
