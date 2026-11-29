"""Inputs shared by analyses over labeled groups of AnnData observations."""

from collections.abc import Hashable, Sequence
from typing import TYPE_CHECKING

import pandas as pd
from scipy.sparse import issparse

if TYPE_CHECKING:
    from anndata import AnnData


def cell_matrix(
    adata: "AnnData",
    *,
    obsm_key: str | None,
    layer_key: str | None,
    default_x: bool = False,
):
    """Select exactly one matrix while retaining its dtype and sparsity."""
    if layer_key is not None and obsm_key is not None:
        raise ValueError("Select either an obsm_key or a layer_key")
    if layer_key is not None:
        matrix = adata.layers[layer_key]
        location = f"layers[{layer_key!r}]"
    elif obsm_key is None and default_x:
        matrix = adata.X
        location = "X"
    else:
        key = "X_pca" if obsm_key is None else obsm_key
        matrix = adata.obsm[key]
        location = f"obsm[{key!r}]"
    if isinstance(matrix, pd.DataFrame):
        matrix = matrix.to_numpy()
    if (
        matrix is None
        or matrix.ndim != 2
        or not matrix.shape[1]
        or matrix.dtype.kind not in "fiub"
    ):
        raise ValueError(f"{location} must be a nonempty real numeric matrix")
    if issparse(matrix) and matrix.format not in ("csr", "csc"):
        return matrix.tocsr()
    return matrix


def carry_constant_obs(
    result: "AnnData", obs: pd.DataFrame, columns: Sequence[str]
) -> None:
    """Copy columns with one value per group onto the result's observed groups."""
    grouped = obs.groupby(list(columns), observed=True)
    constant = grouped.first().loc[:, grouped.nunique(dropna=False).max() == 1]
    constant = constant.dropna(axis="columns", how="all")
    keys = (
        pd.Index(result.obs[columns[0]])
        if len(columns) == 1
        else pd.MultiIndex.from_frame(result.obs[list(columns)])
    )
    aligned = constant.reindex(keys).set_axis(result.obs_names)
    for column in aligned:
        result.obs[column] = aligned[column]


def group_axis(
    labels: pd.Series, groups: Sequence[Hashable] | None, *, index_name: str
):
    """Return the output axis and row positions for observed groups."""
    if labels.isna().any():
        raise ValueError(f"obs[{index_name!r}] contains missing group labels")
    if isinstance(groups, str):
        raise TypeError("groups must be a sequence of labels")
    axis = pd.Index(labels.unique() if groups is None else groups, name=index_name)
    if not len(axis):
        raise ValueError("groups must contain at least one label")
    if not axis.is_unique:
        raise ValueError("groups contains duplicate labels")
    indices = labels.groupby(labels, observed=True, sort=False).indices
    missing = [label for label in axis if label not in indices]
    if missing:
        raise ValueError(f"Groups absent from obs[{index_name!r}]: {missing!r}")
    return axis, indices
