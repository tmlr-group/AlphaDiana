"""Aggregate observed cells into sample-level expression or embedding profiles."""

from typing import TYPE_CHECKING, Literal

import pandas as pd

if TYPE_CHECKING:
    from anndata import AnnData

Aggregation = Literal["count_nonzero", "mean", "sum", "var", "median"]


def aggregate_pseudobulk(
    adata: "AnnData",
    *,
    target_col: str = "perturbation",
    groups_col: str | None = None,
    layer_key: str | None = None,
    embedding_key: str | None = None,
    mode: Aggregation = "sum",
) -> "AnnData":
    """Aggregate by the target column and an optional second grouping column.

    The selected statistic is retained in both `.X` and `.layers[mode]`.
    Observation columns are carried over when their values are constant
    within every group.
    """
    from anndata import AnnData
    from scanpy.get import aggregate

    if layer_key is not None and embedding_key is not None:
        raise ValueError("Select either a layer_key or an embedding_key")
    if groups_col == target_col:
        raise ValueError("target_col and groups_col must be different columns")
    columns = [target_col] if groups_col is None else [target_col, groups_col]
    obs = adata.obs.copy()
    for column in columns:
        if column not in obs:
            raise ValueError(f"obs[{column!r}] is required for pseudobulk aggregation")
    obs[target_col] = obs[target_col].astype("category")
    if embedding_key is not None:
        if embedding_key not in adata.obsm:
            raise ValueError(f"obsm[{embedding_key!r}] is required for pseudobulk aggregation")
        data = AnnData(X=adata.obsm[embedding_key], obs=obs)
    elif layer_key is not None:
        if layer_key not in adata.layers:
            raise ValueError(f"layers[{layer_key!r}] is required for pseudobulk aggregation")
        data = AnnData(obs=obs, var=adata.var.copy(), layers={layer_key: adata.layers[layer_key]})
    else:
        data = AnnData(X=adata.X, obs=obs, var=adata.var.copy())
    result = aggregate(data, by=columns, func=mode, layer=layer_key)
    result.X = result.layers[mode]

    # Join on the actual group columns so composite observation names are opaque.
    grouped = obs.groupby(columns, observed=True)
    constant = grouped.first().loc[:, grouped.nunique(dropna=False).max() == 1]
    constant = constant.dropna(axis="columns", how="all")
    keys = pd.Index(result.obs[target_col]) if groups_col is None else pd.MultiIndex.from_frame(result.obs[columns])
    constant = constant.reindex(keys)
    constant.index = result.obs_names
    for column in constant:
        result.obs[column] = constant[column]
    result.obs[target_col] = result.obs[target_col].astype("category")
    return result
