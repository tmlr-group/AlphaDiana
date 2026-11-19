"""Cell-pair Euclidean reductions with pertpy's input precision."""

import warnings

import numpy as np
from numba import njit, prange
from sklearn.metrics import pairwise_distances

# Kernels adapted from pertpy revision 9829c1a284c7bd2e9e5706fd4a743f46f45fb875.
# MIT, see third_party/pertpy-LICENSE.txt.


@njit(cache=True)
def _euclidean(left: np.ndarray, right: np.ndarray) -> float:
    total = 0.0
    for feature in range(left.shape[0]):
        difference = left[feature] - right[feature]
        total += difference * difference
    return np.sqrt(total)


@njit(parallel=True, cache=True, fastmath=True)
def _sum_within(values: np.ndarray) -> float:
    n_samples = len(values)
    total = 0.0
    for row in prange((n_samples + 1) // 2):
        row_total = 0.0
        for column in range(row + 1, n_samples):
            row_total += _euclidean(values[row], values[column])
        # Pair the longest remaining row with the shortest to balance workers.
        mirror = n_samples - 1 - row
        if mirror != row:
            for column in range(mirror + 1, n_samples):
                row_total += _euclidean(values[mirror], values[column])
        total += row_total
    return 2 * total


@njit(parallel=True, cache=True, fastmath=True)
def _sum_between(left: np.ndarray, right: np.ndarray) -> float:
    total = 0.0
    for i in prange(len(left)):
        for j in range(len(right)):
            total += _euclidean(left[i], right[j])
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
        return _sum_within(left) / len(left) ** 2
    return _sum_between(left, right) / (len(left) * len(right))
