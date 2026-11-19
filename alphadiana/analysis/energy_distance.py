"""Pairwise energy distance on an existing cell representation."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.sparse import issparse
from scipy.spatial.distance import cdist

from alphadiana.analysis._cell_grouping import cell_matrix, group_axis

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
    obsm_key: str | None = None,
    layer_key: str | None = None,
    groups: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Return non-bootstrap Euclidean energy distances in the requested group order.

    Without an explicit selection, groups follow first occurrence in obs.
    Dense and sparse real-valued representations are accepted. Selected
    groups must be distinct observed string labels.
    """
    axis, indices = group_axis(adata.obs[groupby], groups, index_name=groupby)
    if any(not isinstance(label, str) for label in axis):
        raise ValueError("groups must contain string labels")
    embedding = cell_matrix(adata, obsm_key=obsm_key, layer_key=layer_key)

    cells = []
    for label in axis:
        selected = embedding[indices[label]]
        array = np.asarray(selected.toarray() if issparse(selected) else selected, dtype=np.float64)
        if not np.isfinite(array).all():
            raise ValueError(f"Selected cell matrix contains non-finite values in {label!r}")
        cells.append(array)

    within = [_mean_euclidean(group, group) for group in cells]
    matrix = np.zeros((len(axis), len(axis)))
    for i, left in enumerate(cells):
        for j in range(i + 1, len(cells)):
            between = _mean_euclidean(left, cells[j])
            matrix[i, j] = 2 * between - within[i] - within[j]
            matrix[j, i] = 2 * between - within[j] - within[i]
    if not np.isfinite(matrix).all():
        raise ValueError("Energy distances overflowed for the selected representation")
    frame = pd.DataFrame(matrix, index=axis, columns=axis)
    frame.name = "pairwise edistance"
    return frame
