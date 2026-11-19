"""Contrast-based permutation tests for Euclidean energy distance."""

# These reductions follow pertpy 1.5.1. See third_party/pertpy-LICENSE.txt.

from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from numba import njit, prange
from scipy.sparse import issparse
from sklearn.metrics import pairwise_distances
from statsmodels.stats.multitest import multipletests

from alphadiana.analysis._cell_grouping import cell_matrix

if TYPE_CHECKING:
    from anndata import AnnData


@njit(cache=True)
def _euclidean(left, right):
    squared = 0.0
    for column in range(left.shape[0]):
        difference = left[column] - right[column]
        squared += difference * difference
    return np.sqrt(squared)


@njit(parallel=True, cache=True, fastmath=True)
def _within_sum(cells):
    total = 0.0
    n_cells = len(cells)
    # Pair a short row with a long row to balance the triangular traversal.
    for row in prange((n_cells + 1) // 2):
        row_total = 0.0
        for column in range(row + 1, n_cells):
            row_total += _euclidean(cells[row], cells[column])
        mirror = n_cells - 1 - row
        if mirror != row:
            for column in range(mirror + 1, n_cells):
                row_total += _euclidean(cells[mirror], cells[column])
        total += row_total
    return 2 * total


@njit(parallel=True, cache=True, fastmath=True)
def _between_sum(left, right):
    total = 0.0
    for row in prange(len(left)):
        for column in range(len(right)):
            total += _euclidean(left[row], right[column])
    return total


@njit(parallel=True, cache=True, fastmath=True)
def _split_row_sums(distances, mask, rows):
    within = np.empty(len(rows))
    between = np.empty(len(rows))
    for index in prange(len(rows)):
        inside = 0.0
        outside = 0.0
        for column in range(len(mask)):
            distance = distances[rows[index], column]
            if mask[column]:
                inside += distance
            else:
                outside += distance
        within[index] = inside
        between[index] = outside
    return within, between


def _energy_from_distances(distances, in_group, total):
    # Symmetry lets us calculate both within-group sums from the smaller side.
    smaller = in_group if in_group.sum() * 2 <= len(in_group) else ~in_group
    rows = np.flatnonzero(smaller)
    within_rows, between_rows = _split_row_sums(distances, smaller, rows)
    inside = within_rows.sum()
    between = between_rows.sum()
    n_small = len(rows)
    n_large = len(smaller) - n_small
    outside = total - inside - 2 * between
    return 2 * (between / (n_small * n_large)) - inside / n_small**2 - outside / n_large**2


def _energy_from_cells(cells, in_group):
    left, right = cells[in_group], cells[~in_group]
    within_left = _within_sum(left) / len(left)**2
    within_right = _within_sum(right) / len(right)**2
    between = _between_sum(left, right) / (len(left) * len(right))
    return 2 * between - within_left - within_right


def permutation_test_energy_distance(
    adata: "AnnData",
    *,
    contrast: str,
    groupby: str = "perturbation",
    obsm_key: str | None = None,
    layer_key: str | None = None,
    n_perms: int = 1000,
    padj_threshold: float = 0.05,
    correction: str = "holm-sidak",
    method: Literal["precomputed", "direct"] = "precomputed",
    cell_wise_metric: str = "euclidean",
    random_state: int | np.random.Generator | None = None,
) -> pd.DataFrame:
    """Test each observed group against one contrast using shuffled labels.

    Keep cell counts fixed for every shuffle. The direct path recomputes cell
    distances. The precomputed path caches distances for each two-group subset.
    Supply a seed or generator for repeatable results.
    """
    if n_perms < 1:
        raise ValueError("n_perms must be positive")
    if not 0 < padj_threshold < 1:
        raise ValueError("padj_threshold must be between zero and one")
    if method not in ("precomputed", "direct"):
        raise ValueError(f"Unknown energy-distance test method {method!r}")
    grouping = adata.obs[groupby]
    if grouping.isna().any():
        raise ValueError(f"obs[{groupby!r}] contains missing group labels")
    axis = pd.Index(grouping.unique())
    if contrast not in axis:
        raise ValueError(f"Contrast group {contrast!r} is absent from obs[{groupby!r}]")
    if len(axis) < 2:
        raise ValueError("At least one group besides the contrast is required")
    embedding = cell_matrix(adata, obsm_key=obsm_key, layer_key=layer_key)
    rng = np.random.default_rng(random_state)

    observed = np.zeros(len(axis))
    exceedances = np.zeros(len(axis), dtype=int)
    cached = []
    for index, group in enumerate(axis):
        if group == contrast:
            continue
        subset = grouping.isin([group, contrast]).to_numpy()
        in_group = (grouping[subset] == group).to_numpy()
        cells = embedding[subset]
        if method == "precomputed":
            distances = pairwise_distances(cells, cells, metric=cell_wise_metric)
            total = distances.sum(dtype=np.float64)
            observed[index] = _energy_from_distances(distances, in_group, total)
            cached.append((index, in_group, distances, total))
        else:
            cells = cells.toarray() if issparse(cells) else cells
            if not np.isfinite(cells).all():
                raise ValueError("Selected cell matrix contains non-finite values")
            if cells.dtype not in (np.float32, np.float64):
                cells = cells.astype(np.float64)
            observed[index] = _energy_from_cells(cells, in_group)
            for _ in range(n_perms):
                candidate = _energy_from_cells(cells, rng.permutation(in_group))
                exceedances[index] += candidate > observed[index]
    if method == "precomputed":
        for _ in range(n_perms):
            for index, in_group, distances, total in cached:
                candidate = _energy_from_distances(distances, rng.permutation(in_group), total)
                exceedances[index] += candidate > observed[index]

    return _permutation_result(axis, contrast, observed, exceedances, n_perms, padj_threshold, correction)


def _permutation_result(axis, contrast, observed, exceedances, n_perms, padj_threshold, correction):
    # Upstream includes the contrast's floor p-value in the correction family.
    pvalues = np.maximum(exceedances, 1) / n_perms
    adjusted_significant, adjusted, _, _ = multipletests(
        pvalues, alpha=padj_threshold, method=correction,
    )
    result = pd.DataFrame(
        {
            "distance": observed,
            "pvalue": pvalues,
            "significant": pvalues < padj_threshold,
            "pvalue_adj": adjusted,
            "significant_adj": adjusted_significant,
        },
        index=axis,
    )
    result.loc[contrast, ["pvalue", "pvalue_adj"]] = 1.0
    result.loc[contrast, ["significant", "significant_adj"]] = False
    return result
