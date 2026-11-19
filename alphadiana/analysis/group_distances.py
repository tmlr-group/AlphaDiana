"""Compare aggregate profiles of observed cell groups."""

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

import numpy as np
import pandas as pd
from scipy.sparse import issparse
from scipy.spatial.distance import cosine, mahalanobis
from scipy.stats import kendalltau, pearsonr, spearmanr
from sklearn.metrics import r2_score

from alphadiana.analysis._cell_grouping import cell_matrix, group_axis

if TYPE_CHECKING:
    from anndata import AnnData


def _kendall_distance(left: np.ndarray, right: np.ndarray) -> float:
    size = len(left)
    tau = kendalltau(left, right).statistic
    return (1 - tau) * size * (size - 1) / 4


def _euclidean_distance(left: np.ndarray, right: np.ndarray) -> float:
    return np.linalg.norm(left - right, ord=2)


_NORMALIZED_NORMS = {"mse": 2, "mean_absolute_error": 1}
_PROFILE_DISTANCES = {
    "euclidean": _euclidean_distance,
    "root_mean_squared_error": _euclidean_distance,
    "pearson_distance": lambda left, right: 1 - pearsonr(left, right).statistic,
    "spearman_distance": lambda left, right: 1 - spearmanr(left, right).statistic,
    "kendalltau_distance": _kendall_distance,
    "cosine_distance": cosine,
    "r2_distance": lambda left, right: 1 - r2_score(left, right),
}


class BootstrapDistance(NamedTuple):
    """Population mean and variance of the resampled distances."""

    mean: float
    variance: float


def _dense_cells(values) -> np.ndarray:
    cells = values.toarray() if issparse(values) else np.asarray(values)
    if cells.ndim != 2 or 0 in cells.shape or cells.dtype.kind not in "fiub":
        raise ValueError("Cell groups must be nonempty real numeric matrices")
    if not np.isfinite(cells).all():
        raise ValueError("Cell group contains non-finite values")
    return cells


def _paired_cells(left, right) -> tuple[np.ndarray, np.ndarray]:
    left, right = _dense_cells(left), _dense_cells(right)
    if left.shape[1] != right.shape[1]:
        raise ValueError("The two cell groups must have the same feature count")
    return left, right


@dataclass(frozen=True)
class GroupDistance:
    """A pertpy profile metric with scalar, pairwise and one-sided entry points.

    Select `obsm_key` or `layer_key` for AnnData inputs. The default uses
    `obsm["X_pca"]`. Scalar methods take two cells-by-features matrices.
    """

    metric: str = "euclidean"
    agg_fct: Callable = np.mean
    obsm_key: str | None = None
    layer_key: str | None = None

    def __post_init__(self) -> None:
        if self.metric not in _PROFILE_DISTANCES and self.metric not in _NORMALIZED_NORMS and self.metric != "mahalanobis":
            raise ValueError(f"Unknown group profile distance {self.metric!r}")
        if self.obsm_key is not None and self.layer_key is not None:
            raise ValueError("Select either an obsm_key or a layer_key")

    def _distance(self, left: np.ndarray, right: np.ndarray) -> float:
        left_profile = self.agg_fct(left, axis=0)
        right_profile = self.agg_fct(right, axis=0)
        if self.metric == "mahalanobis":
            inverse_covariance = np.linalg.inv(np.cov(left.T))
            return mahalanobis(left_profile, right_profile, inverse_covariance)
        if self.metric in _NORMALIZED_NORMS:
            order = _NORMALIZED_NORMS[self.metric]
            return np.linalg.norm(left_profile - right_profile, ord=order) ** order / left.shape[1]
        return _PROFILE_DISTANCES[self.metric](left_profile, right_profile)

    def _bootstrap(self, left, right, n_bootstrap, random_state) -> BootstrapDistance:
        if n_bootstrap < 1:
            raise ValueError("n_bootstrap must be positive")
        rng = np.random.default_rng(random_state)
        draws = []
        for _ in range(n_bootstrap):
            x = left[rng.choice(len(left), size=len(left), replace=True)]
            y = right[rng.choice(len(right), size=len(right), replace=True)]
            draws.append(self._distance(x, y))
        return BootstrapDistance(float(np.mean(draws)), float(np.var(draws)))

    def __call__(self, left, right) -> float:
        """Measure the distance with the left profile as the reference."""
        return float(self._distance(*_paired_cells(left, right)))

    def bootstrap(self, left, right, *, n_bootstrap: int = 100, random_state: int = 0) -> BootstrapDistance:
        """Resample both groups independently at their original sizes."""
        left, right = _paired_cells(left, right)
        return self._bootstrap(left, right, n_bootstrap, random_state)

    def pairwise(
        self,
        adata: "AnnData",
        *,
        groupby: str,
        groups: Sequence[Hashable] | None = None,
        bootstrap: bool = False,
        n_bootstrap: int = 100,
        random_state: int = 0,
    ) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
        """Return a pairwise matrix, plus a variance matrix when resampling."""
        axis, indices = group_axis(adata.obs[groupby], groups, index_name=groupby)
        matrix = cell_matrix(adata, obsm_key=self.obsm_key, layer_key=self.layer_key)
        cells = [matrix[indices[label]] for label in axis]
        means = np.zeros((len(axis), len(axis)))
        variances = np.zeros_like(means)
        for i, group in enumerate(cells):
            left = _dense_cells(group)
            for j in range(i if bootstrap else i + 1, len(axis)):
                right = left if j == i else _dense_cells(cells[j])
                if bootstrap:
                    estimate = self._bootstrap(left, right, n_bootstrap, random_state)
                    means[i, j] = means[j, i] = estimate.mean
                    variances[i, j] = variances[j, i] = estimate.variance
                else:
                    means[i, j] = means[j, i] = self._distance(left, right)
        result = pd.DataFrame(means, index=axis, columns=axis)
        if not bootstrap:
            result.name = f"pairwise {self.metric}"
            return result
        variance = pd.DataFrame(variances, index=axis, columns=axis).fillna(0)
        variance.name = f"pairwise {self.metric} variance"
        return result.fillna(0), variance

    def onesided_distances(
        self,
        adata: "AnnData",
        *,
        groupby: str,
        selected_group: Hashable,
        groups: Sequence[Hashable] | None = None,
        bootstrap: bool = False,
        n_bootstrap: int = 100,
        random_state: int = 0,
    ) -> pd.Series | tuple[pd.Series, pd.Series]:
        """Compare each requested group with one selected group in label order."""
        axis, indices = group_axis(adata.obs[groupby], groups, index_name=groupby)
        if selected_group not in indices:
            raise ValueError(f"Group {selected_group!r} is absent from obs[{groupby!r}]")
        matrix = cell_matrix(adata, obsm_key=self.obsm_key, layer_key=self.layer_key)
        selected = _dense_cells(matrix[indices[selected_group]])
        means = pd.Series(index=axis, dtype=float, name=f"{self.metric} to {selected_group}")
        variances = pd.Series(index=axis, dtype=float, name=f"pairwise {self.metric} variance to {selected_group}")
        for label in axis:
            if not bootstrap and label == selected_group:
                means.loc[label] = 0.0
                continue
            cells = _dense_cells(matrix[indices[label]])
            if bootstrap:
                estimate = self._bootstrap(cells, selected, n_bootstrap, random_state)
                means.loc[label], variances.loc[label] = estimate
            else:
                means.loc[label] = self._distance(cells, selected)
        return (means, variances.fillna(0)) if bootstrap else means
