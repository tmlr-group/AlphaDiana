"""Milo neighborhood means, groups, and pseudobulk group markers."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from alphadiana.analysis.milo_abundance import _memberships

if TYPE_CHECKING:
    from anndata import AnnData

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def add_milo_neighborhood_expression(
    cells: AnnData, neighborhoods: AnnData, *, layer: str | None = None
) -> csr_matrix:
    """Store and return the neighborhood-by-feature mean expression."""
    memberships = _memberships(cells, neighborhoods)
    expression = cells.X if layer is None else cells.layers[layer]
    if expression is None:
        raise ValueError("Provide expression in X or a layer")
    total = np.asarray(memberships.sum(axis=0)).ravel()
    if (total <= 0).any():
        raise ValueError("Every neighborhood must have a member cell")
    means = csr_matrix(memberships.T @ expression).multiply(1 / total[:, None]).tocsr()
    neighborhoods.varm["expr" if layer is None else f"expr_{layer}"] = means
    return means


def _subset_mask(names: pd.Index, subset: Sequence | pd.Series | np.ndarray | None):
    if subset is None:
        return np.ones(len(names), dtype=bool)
    if isinstance(subset, pd.Series) and pd.api.types.is_bool_dtype(subset):
        if not isinstance(subset.index, pd.RangeIndex):
            if (
                len(subset) != len(names)
                or not subset.index.is_unique
                or not names.isin(subset.index).all()
            ):
                raise ValueError(
                    "Boolean subset labels must match the neighborhood axis"
                )
            subset = subset.reindex(names)
        if subset.isna().any():
            raise ValueError("Boolean subset cannot contain missing values")
        subset = subset.to_numpy(dtype=bool)
    selected = np.asarray(subset)
    if selected.ndim != 1 or selected.size == 0:
        raise ValueError("Select a nonempty vector of neighborhoods")
    if selected.dtype == bool:
        if selected.shape != (len(names),):
            raise ValueError("Boolean subset must match the neighborhood axis")
        return selected
    if np.issubdtype(selected.dtype, np.integer):
        mask = np.zeros(len(names), dtype=bool)
        mask[selected] = True
        return mask
    if not pd.Index(selected).isin(names).all():
        raise ValueError("Neighborhood subset contains unknown names")
    return names.isin(selected)


def group_milo_neighborhoods(
    neighborhoods: AnnData,
    *,
    da_fdr: float = 0.1,
    overlap: int = 1,
    max_lfc_delta: float | None = None,
    merge_discord: bool = False,
    subset_nhoods: Sequence | pd.Series | np.ndarray | None = None,
    key_added: str = "nhood_groups",
) -> pd.Series:
    """Prune the shared-cell graph and assign Louvain group labels."""
    from igraph import Graph

    if not 0 <= da_fdr <= 1 or overlap < 1:
        raise ValueError("Expected da_fdr between 0 and 1 and overlap of at least one")
    da = neighborhoods.var["SpatialFDR"].to_numpy(dtype=float, na_value=np.nan) < da_fdr
    if not da.any():
        raise ValueError(f"No neighborhoods have SpatialFDR < {da_fdr}")
    mask = _subset_mask(neighborhoods.var_names, subset_nhoods)
    if not mask.any():
        raise ValueError("Select at least one neighborhood")
    adjacency = csr_matrix(neighborhoods.varp["nhood_connectivities"])[mask][:, mask]
    adjacency.sort_indices()
    adjacency = adjacency.tocoo()
    rows, cols = adjacency.row, adjacency.col
    da = da[mask]
    log_fc = neighborhoods.var["logFC"].to_numpy(dtype=float, na_value=np.nan)[mask]
    keep = adjacency.data >= overlap
    if not merge_discord:
        sign = np.sign(log_fc)
        keep &= ~(da[rows] & da[cols] & (sign[rows] * sign[cols] < 0))
    if max_lfc_delta is not None:
        keep &= np.abs(log_fc[rows] - log_fc[cols]) <= max_lfc_delta
    graph = Graph(
        n=adjacency.shape[0],
        edges=list(zip(rows[keep], cols[keep], strict=True)),
        directed=False,
    )
    groups = pd.Series(pd.NA, index=neighborhoods.var_names, dtype="object")
    groups.loc[mask] = np.asarray(graph.community_multilevel().membership, dtype=str)
    neighborhoods.var[key_added] = pd.Categorical(groups)
    return neighborhoods.var[key_added]


def annotate_milo_cells_from_groups(
    cells: AnnData,
    neighborhoods: AnnData,
    *,
    nhood_group_key: str = "nhood_groups",
    min_nhoods: int = 1,
    key_added: str = "nhood_groups",
) -> pd.Series:
    """Assign each cell its most frequent labeled neighborhood group."""
    memberships = _memberships(cells, neighborhoods)
    labels = neighborhoods.var[nhood_group_key]
    categories = labels.dropna().unique()
    if len(categories) == 0:
        raise ValueError("Neighborhoods have no group labels")
    counts = np.column_stack(
        [
            np.asarray(
                memberships[:, labels.eq(group).fillna(False).to_numpy()].sum(axis=1)
            ).ravel()
            for group in categories
        ]
    )
    assigned = np.asarray(categories, dtype=object)[counts.argmax(axis=1)]
    assigned[counts.sum(axis=1) < max(min_nhoods, 1)] = pd.NA
    cells.obs[key_added] = pd.Categorical(assigned)
    return cells.obs[key_added]


def _group_pseudobulk(cells, columns, group_key, layer):
    from anndata import AnnData
    from scanpy.get import aggregate

    labeled = cells[cells.obs[group_key].notna()]
    if labeled.n_obs == 0:
        raise ValueError("No cells have a neighborhood group label")
    observations = labeled.obs[columns].astype("category")
    if observations.isna().any(axis=None):
        raise ValueError("Sample IDs and covariates must be present for grouped cells")
    observed_groups = observations.drop_duplicates().sort_values(columns)
    index = pd.MultiIndex.from_frame(observed_groups)
    codes = index.get_indexer(pd.MultiIndex.from_frame(observations))
    obs = pd.DataFrame(
        {
            "pseudobulk_group": pd.Categorical.from_codes(
                codes, categories=range(len(index))
            )
        },
        index=observations.index,
    )
    expression = labeled.X if layer is None else labeled.layers[layer]
    if expression is None:
        raise ValueError("Provide expression in X or a layer")
    counts = aggregate(
        AnnData(expression, obs=obs, var=labeled.var),
        by="pseudobulk_group",
        func="sum",
    )
    metadata = observed_groups.iloc[
        counts.obs["pseudobulk_group"].to_numpy(dtype=int)
    ].copy()
    metadata.index = counts.obs_names
    counts.obs = metadata
    counts.X = counts.layers["sum"]
    return counts


def find_milo_group_markers(
    cells: AnnData,
    *,
    group_to_compare: str | None = None,
    baseline: str | None = None,
    nhood_group_key: str = "nhood_groups",
    sample_col: str = "sample",
    covariates: Sequence[str] = (),
    layer: str | None = None,
    n_top_genes: int | None = None,
    var_names: Collection[str] | None = None,
    solver: Literal["pydeseq2", "edger"] = "pydeseq2",
) -> pd.DataFrame:
    """Test sample-by-group pseudobulk marker counts for one or all groups."""
    import scanpy as sc

    if solver == "pydeseq2":
        from alphadiana.analysis.expression_pydeseq2 import (
            fit_pydeseq2_expression as fit,
        )
    elif solver == "edger":
        from alphadiana.analysis.expression_edger import fit_edger_expression as fit
    else:
        raise ValueError("Choose the pydeseq2 or edger solver")
    if (group_to_compare is None) != (baseline is None) or (
        baseline is not None and group_to_compare == baseline
    ):
        raise ValueError(
            "Provide two distinct group levels, or omit both for one-vs-rest"
        )
    by = list(dict.fromkeys([sample_col, nhood_group_key, *covariates]))
    aggregate = _group_pseudobulk(cells, by, nhood_group_key, layer)
    groups = (
        aggregate.obs[nhood_group_key].astype("category").cat.remove_unused_categories()
    )
    if groups.nunique() < 2:
        raise ValueError(
            "Expected at least two neighborhood groups with assigned cells"
        )
    if baseline is not None and not {baseline, group_to_compare}.issubset(
        groups.cat.categories
    ):
        raise ValueError("Both group levels must be present after aggregation")
    if var_names is not None:
        aggregate = aggregate[:, list(var_names)].copy()
    elif n_top_genes:
        normalized = aggregate.copy()
        sc.pp.normalize_total(normalized)
        sc.pp.log1p(normalized)
        sc.pp.highly_variable_genes(
            normalized, n_top_genes=min(n_top_genes, normalized.n_vars)
        )
        aggregate = aggregate[:, normalized.var["highly_variable"].to_numpy()].copy()

    def compare(data, column, denominator, numerator):
        terms = [
            name if name.isidentifier() else f"`{name}`"
            for name in [*covariates, column]
        ]
        design = "~" + " + ".join(terms)
        model = fit(data, design=design)
        vector = model.contrast(
            column=column, baseline=denominator, group_to_compare=numerator
        )
        return model.test_contrasts(vector)[
            ["variable", "log_fc", "p_value", "adj_p_value"]
        ].reset_index(drop=True)

    if baseline is not None:
        return compare(aggregate, nhood_group_key, baseline, group_to_compare)
    results = []
    comparison_col = "nhood_group_ovr"
    while comparison_col in aggregate.obs:
        comparison_col += "_"
    for group in groups.cat.categories:
        other = "other" if str(group) == "rest" else "rest"
        recoded = aggregate.copy()
        recoded.obs[comparison_col] = pd.Categorical(
            np.where(groups == group, str(group), other), categories=[other, str(group)]
        )
        results.append(
            compare(recoded, comparison_col, other, str(group)).assign(group=group)
        )
    return pd.concat(results, ignore_index=True)
