"""Monte Carlo permutation testing for observed group distances."""

from collections.abc import Iterator
from functools import partial
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from sklearn.metrics import pairwise_distances

from alphadiana.analysis._cell_grouping import cell_matrix, group_axis
from alphadiana.analysis.energy_distance_permutation import (
    _permutation_result,
    permutation_test_energy_distance,
)
from alphadiana.analysis.group_distances import GroupDistance

if TYPE_CHECKING:
    from anndata import AnnData


def permutation_test_group_distance(
    adata: "AnnData",
    *,
    distance: GroupDistance,
    contrast: str,
    groupby: str = "perturbation",
    n_perms: int = 1000,
    padj_threshold: float = 0.05,
    correction: str = "holm-sidak",
    method: Literal["auto", "direct", "precomputed"] = "auto",
    random_state: int | np.random.Generator | None = None,
) -> pd.DataFrame:
    """Test each observed group against a reference by shuffling cell labels."""
    precomputed_metrics = {"edistance", "mean_pairwise"}
    if method == "auto":
        method = "precomputed" if distance.metric in precomputed_metrics else "direct"
    if method not in ("direct", "precomputed"):
        raise ValueError(f"Unknown distance permutation method {method!r}")
    if method == "precomputed" and distance.metric not in precomputed_metrics:
        raise ValueError(f"{distance.metric!r} does not use precomputed distances")
    if distance.metric == "classifier_cp":
        raise ValueError("classifier_cp requires labels for all training groups")
    if n_perms < 1:
        raise ValueError("n_perms must be positive")
    if not 0 < padj_threshold < 1:
        raise ValueError("padj_threshold must be between zero and one")
    grouping = adata.obs[groupby]
    axis, indices = group_axis(grouping, None, index_name=groupby)
    axis.name = None
    if contrast not in indices:
        raise ValueError(f"Contrast group {contrast!r} is absent from obs[{groupby!r}]")
    cells = cell_matrix(adata, obsm_key=distance.obsm_key, layer_key=distance.layer_key)
    if len(axis) == 1:
        return _permutation_result(
            axis,
            contrast,
            np.zeros(1),
            np.zeros(1),
            n_perms,
            padj_threshold,
            correction,
        )
    if distance.metric == "edistance":
        return permutation_test_energy_distance(
            adata,
            contrast=contrast,
            groupby=groupby,
            obsm_key=distance.obsm_key,
            layer_key=distance.layer_key,
            n_perms=n_perms,
            padj_threshold=padj_threshold,
            correction=correction,
            method=method,
            cell_wise_metric=distance.cell_wise_metric,
            random_state=random_state,
        )
    rng = np.random.default_rng(random_state)
    samples = partial(_contrast_samples, cells, grouping, axis, contrast)
    if method == "precomputed":
        observed, exceedances = _permutation_test_cached(
            distance, samples(), len(axis), n_perms, rng
        )
    else:
        observed, exceedances = _permutation_test_direct(
            distance, samples, len(axis), n_perms, rng
        )
    return _permutation_result(
        axis,
        contrast,
        observed,
        exceedances,
        n_perms,
        padj_threshold,
        correction,
    )


def _contrast_samples(cells, grouping, axis, contrast) -> Iterator:
    for index, label in enumerate(axis):
        if label != contrast:
            subset = grouping.isin([label, contrast]).to_numpy()
            yield index, cells[subset], grouping[subset].eq(label).to_numpy()


def _permutation_test_direct(distance, samples, n_groups, n_perms, rng):
    observed = np.zeros(n_groups)
    null = np.full((n_groups, n_perms), np.nan)
    for index, cells, in_group in samples():
        for trial in range(n_perms):
            shuffled = rng.permutation(in_group)
            null[index, trial] = distance(cells[shuffled], cells[~shuffled])
    # The reference evaluates stochastic metrics on observed labels after the null runs.
    for index, cells, in_group in samples():
        observed[index] = distance(cells[in_group], cells[~in_group])
    return observed, (null > observed[:, None]).sum(axis=1)


def _permutation_test_cached(distance, samples, n_groups, n_perms, rng):
    observed = np.zeros(n_groups)
    exceedances = np.zeros(n_groups, dtype=int)
    cache = []
    for index, cells, in_group in samples:
        costs = pairwise_distances(cells, cells, metric=distance.cell_wise_metric)
        observed[index] = distance._precomputed_distance(costs, in_group, ~in_group)
        cache.append((index, costs, in_group))
    for _ in range(n_perms):
        for index, costs, in_group in cache:
            shuffled = rng.permutation(in_group)
            candidate = distance._precomputed_distance(costs, shuffled, ~shuffled)
            exceedances[index] += candidate > observed[index]
    return observed, exceedances
