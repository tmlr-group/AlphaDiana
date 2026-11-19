"""Pairwise energy distance on an existing cell representation."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.sparse import issparse
from scipy.spatial.distance import cdist

if TYPE_CHECKING:
    from anndata import AnnData


def _mean_euclidean(left: np.ndarray, right: np.ndarray) -> float:
    # Bound the temporary pairwise distance array, even for unbalanced groups.
    columns = min(len(right), 1024)
    rows = 2**20 // columns
    total = 0.0
    for row in range(0, len(left), rows):
        for col in range(0, len(right), columns):
            total += cdist(left[row : row + rows], right[col : col + columns]).sum()
    return total / (len(left) * len(right))


def pairwise_energy_distance(
    adata: "AnnData",
    *,
    groupby: str = "perturbation",
    obsm_key: str = "X_pca",
    groups: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Return non-bootstrap Euclidean energy distances in the requested group order.

    Without an explicit selection, groups follow first occurrence in obs.
    Dense and sparse real-valued representations are accepted. Selected
    groups must be distinct observed string labels.
    """
    grouping = adata.obs[groupby]
    if grouping.isna().any():
        raise ValueError(f"obs[{groupby!r}] contains missing group labels")
    indices = grouping.groupby(grouping, observed=True, sort=False).indices
    if isinstance(groups, str):
        raise TypeError("groups must be a sequence of labels")
    group_values = grouping.unique() if groups is None else groups
    labels = list(group_values)
    if not labels or any(not isinstance(label, str) for label in labels):
        raise ValueError("groups must contain at least one string label")
    if len(set(labels)) != len(labels):
        raise ValueError("groups contains duplicate labels")
    missing = [label for label in labels if label not in indices]
    if missing:
        raise ValueError(f"Groups absent from obs[{groupby!r}]: {missing!r}")

    embedding = adata.obsm[obsm_key]
    if embedding.ndim != 2 or not embedding.shape[1]:
        raise ValueError(f"obsm[{obsm_key!r}] must be a nonempty 2-D representation")
    if hasattr(embedding, "to_numpy"):
        embedding = embedding.to_numpy()
    if embedding.dtype.kind not in "fiub":
        raise ValueError(f"obsm[{obsm_key!r}] must contain real numeric values")
    if issparse(embedding):
        embedding = embedding.tocsr()

    cells = []
    for label in labels:
        selected = embedding[indices[label]]
        array = np.asarray(selected.toarray() if issparse(selected) else selected, dtype=np.float64)
        if not np.isfinite(array).all():
            raise ValueError(f"obsm[{obsm_key!r}] contains non-finite values in {label!r}")
        cells.append(array)

    within = [_mean_euclidean(group, group) for group in cells]
    matrix = np.zeros((len(labels), len(labels)))
    for i, left in enumerate(cells):
        for j in range(i + 1, len(cells)):
            between = _mean_euclidean(left, cells[j])
            matrix[i, j] = 2 * between - within[i] - within[j]
            matrix[j, i] = 2 * between - within[j] - within[i]
    if not np.isfinite(matrix).all():
        raise ValueError("Energy distances overflowed for the selected representation")
    axis = pd.Index(group_values, name=groupby)
    frame = pd.DataFrame(matrix, index=axis, columns=axis)
    frame.name = "pairwise edistance"
    return frame
