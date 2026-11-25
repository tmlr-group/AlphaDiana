"""Compare profiles and cell distances between observed groups."""

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NamedTuple
from urllib.parse import quote

import numpy as np
import pandas as pd
from scipy.sparse import issparse
from scipy.spatial.distance import cosine, mahalanobis
from scipy.stats import kendalltau, pearsonr, spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import pairwise_distances, r2_score
from sklearn.preprocessing import MinMaxScaler

from alphadiana.analysis._cell_grouping import cell_matrix, group_axis

if TYPE_CHECKING:
    from anndata import AnnData


def _kendall_distance(left: np.ndarray, right: np.ndarray) -> float:
    size = len(left)
    tau = kendalltau(left, right).statistic
    return (1 - tau) * size * (size - 1) / 4


def _euclidean_distance(left: np.ndarray, right: np.ndarray, **options) -> float:
    return np.linalg.norm(left - right, ord=2, **options)


_NORMALIZED_NORMS = {"mse": 2, "mean_absolute_error": 1}
_CELL_PAIR_METRICS = {"edistance", "mean_pairwise"}
_VALUE_CACHE_METRICS = {"edistance", "mmd"}
_DISTRIBUTION_METRICS = {"sym_kldiv", "t_test", "ks_test", "nb_ll", "mean_var_distribution"}
_CLASSIFIER_METRICS = {"classifier_proba", "classifier_cp"}
_STANDALONE_METRICS = {"mahalanobis", "wasserstein"}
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


def _checked_cells(values, *, require_finite=True):
    if issparse(values):
        cells = values if values.format in ("csr", "csc") else values.tocsr()
    else:
        cells = np.asarray(values)
    if cells.ndim != 2 or 0 in cells.shape or cells.dtype.kind not in "fiub":
        raise ValueError("Cell groups must be nonempty real numeric matrices")
    stored = cells.data if issparse(cells) else cells
    if require_finite and not np.isfinite(stored).all():
        raise ValueError("Cell group contains non-finite values")
    return cells


def _as_dense(values) -> np.ndarray:
    return values.toarray() if issparse(values) else values


def _paired_cells(left, right, *, require_finite=True):
    left = _checked_cells(left, require_finite=require_finite)
    right = _checked_cells(right, require_finite=require_finite)
    if left.shape[1] != right.shape[1]:
        raise ValueError("The two cell groups must have the same feature count")
    return left, right


@dataclass(frozen=True)
class GroupDistance:
    """A pertpy distance with scalar, pairwise and one-sided entry points.

    Select `obsm_key` or `layer_key` for AnnData inputs. The default uses
    `obsm["X_pca"]`. Scalar methods take two cells-by-features matrices.
    """

    metric: str = "euclidean"
    agg_fct: Callable = np.mean
    obsm_key: str | None = None
    layer_key: str | None = None
    cell_wise_metric: str = "euclidean"

    def __post_init__(self) -> None:
        if (
            self.metric not in _PROFILE_DISTANCES
            and self.metric not in _NORMALIZED_NORMS
            and self.metric not in _CELL_PAIR_METRICS | _VALUE_CACHE_METRICS | _DISTRIBUTION_METRICS | _CLASSIFIER_METRICS
            and self.metric not in _STANDALONE_METRICS
        ):
            raise ValueError(f"Unknown group distance {self.metric!r}")
        if self.obsm_key is not None and self.layer_key is not None:
            raise ValueError("Select either an obsm_key or a layer_key")

    def _distance(self, left: np.ndarray, right: np.ndarray, **metric_options) -> float:
        if self.metric in _VALUE_CACHE_METRICS:
            return self._distance_from_group_means(
                self._cell_mean(left, **metric_options),
                self._cell_mean(right, **metric_options),
                self._cell_mean(left, right, **metric_options),
            )
        if self.metric == "mean_pairwise":
            from alphadiana.analysis._cell_pair_metric import mean_cell_distance

            return mean_cell_distance(left, right, **metric_options)
        if self.metric == "wasserstein":
            from alphadiana.analysis._wasserstein_distance import wasserstein_distance

            return wasserstein_distance(left, right, **metric_options)
        if self.metric in _DISTRIBUTION_METRICS:
            from alphadiana.analysis._distribution_distances import DISTANCES

            return DISTANCES[self.metric](left, right, **metric_options)
        if self.metric == "classifier_cp":
            raise NotImplementedError("classifier_cp is only supported by onesided_distances")
        if self.metric == "classifier_proba":
            held_out = np.random.default_rng().choice(len(right), max(1, int(len(right) * 0.2)), replace=False)
            rest = np.setdiff1d(np.arange(len(right)), held_out)
            model = LogisticRegression().fit(
                np.concatenate([left, right[rest]]), ["c"] * len(left) + ["p"] * len(rest),
            )
            return model.predict_proba(right[held_out])[:, 1].mean()
        left_profile = self.agg_fct(left, axis=0)
        right_profile = self.agg_fct(right, axis=0)
        if self.metric in _NORMALIZED_NORMS:
            order = _NORMALIZED_NORMS[self.metric]
            return np.linalg.norm(left_profile - right_profile, ord=order, **metric_options) ** order / left.shape[1]
        if self.metric in {"euclidean", "root_mean_squared_error"}:
            return _euclidean_distance(left_profile, right_profile, **metric_options)
        if metric_options:
            raise TypeError(f"{self.metric!r} does not accept metric options")
        if self.metric == "mahalanobis":
            inverse_covariance = np.linalg.inv(np.cov(left.T))
            return mahalanobis(left_profile, right_profile, inverse_covariance)
        return _PROFILE_DISTANCES[self.metric](left_profile, right_profile)

    def _cell_mean(self, left, right=None, **options) -> float:
        from alphadiana.analysis._cell_pair_metric import (
            mean_cell_distance,
            mean_cell_kernel,
        )

        if self.metric == "mmd":
            return mean_cell_kernel(left, right, **options)
        return mean_cell_distance(left, right, metric="euclidean", **options)

    def _distance_from_group_means(self, within_left, within_right, between) -> float:
        if self.metric == "mmd":
            return within_left + within_right - 2 * between
        return 2 * between - within_left - within_right

    @property
    def precomputed_key(self) -> str:
        """Return the cache key for this matrix location and distance metric."""
        if self.layer_key is not None:
            location, source = "layer", self.layer_key
        else:
            location, source = "obsm", self.obsm_key if self.obsm_key is not None else "X_pca"
        return f"diana_predistances|{location}|{quote(source, safe='')}|{quote(self.cell_wise_metric, safe='')}"

    def precompute_distances(self, adata: "AnnData", *, n_jobs: int = -1) -> None:
        """Store cell-to-cell distances for subsequent pairwise or one-sided calls."""
        if self.metric not in _CELL_PAIR_METRICS:
            raise ValueError(f"{self.metric!r} does not use precomputed cell distances")
        matrix = cell_matrix(adata, obsm_key=self.obsm_key, layer_key=self.layer_key)
        adata.obsp[self.precomputed_key] = pairwise_distances(
            matrix, matrix, metric=self.cell_wise_metric, n_jobs=n_jobs,
        )

    def _cell_distances(self, adata, *, bootstrap, n_jobs, metric_options):
        if self.metric != "mean_pairwise" and not (self.metric == "edistance" and bootstrap):
            return None
        if metric_options:
            raise TypeError("Cached cell distances take no metric options. Use cell_wise_metric.")
        if self.precomputed_key not in adata.obsp:
            self.precompute_distances(adata, n_jobs=n_jobs)
        return adata.obsp[self.precomputed_key]

    def _precomputed_distance(self, distances, left, right) -> float:
        between = distances[np.ix_(left, right)]
        if self.metric == "mean_pairwise":
            # Two-step indexing in pertpy leaves the cross-group block in
            # column-major order, which determines float32 reduction order.
            return np.asfortranarray(between).mean()
        # The original energy kernel accumulates rows in float64 even when
        # scikit-learn returns a float32 distance matrix.
        within_left = distances[np.ix_(left, left)].mean(dtype=np.float64)
        within_right = distances[np.ix_(right, right)].mean(dtype=np.float64)
        return 2 * between.mean(dtype=np.float64) - within_left - within_right

    def _bootstrap(self, left, right, n_bootstrap, random_state, *, distances=None, **metric_options) -> BootstrapDistance:
        rng = np.random.default_rng(random_state)
        draws = []
        n_left, n_right = left.shape[0], right.shape[0]
        for _ in range(n_bootstrap):
            x = left[rng.choice(n_left, size=n_left, replace=True)]
            y = right[rng.choice(n_right, size=n_right, replace=True)]
            if distances is None:
                # Densify each sample after indexing to preserve the reduction order of CSC inputs.
                draws.append(self._distance(_as_dense(x), _as_dense(y), **metric_options))
            else:
                draws.append(self._precomputed_distance(distances, x, y))
        return BootstrapDistance(float(np.mean(draws)), float(np.var(draws)))

    def __call__(self, left, right, **metric_options) -> float:
        """Measure the distance between cells, with the left group as reference."""
        left, right = _paired_cells(left, right, require_finite=self.metric != "ks_test")
        return float(self._distance(_as_dense(left), _as_dense(right), **metric_options))

    def compare_distance(
        self,
        perturbed: np.ndarray,
        predicted: np.ndarray,
        control: np.ndarray,
        *,
        mode: Literal["simple", "scaled"] = "simple",
        fit_to_pert_and_ctrl: bool = False,
        **metric_options,
    ) -> float:
        """Divide distance to observed perturbation by distance to observed control."""
        require_finite = self.metric != "ks_test"
        perturbed, predicted = _paired_cells(perturbed, predicted, require_finite=require_finite)
        control = _checked_cells(control, require_finite=require_finite)
        if control.shape[1] != predicted.shape[1]:
            raise ValueError("Control and predicted groups must have the same feature count")
        perturbed, predicted, control = map(_as_dense, (perturbed, predicted, control))
        if mode == "scaled":
            fit_data = np.vstack((perturbed, control)) if fit_to_pert_and_ctrl else control
            scaler = MinMaxScaler().fit(fit_data)
            perturbed = scaler.transform(perturbed)
            predicted = scaler.transform(predicted)
        elif mode != "simple":
            raise ValueError(f"Unknown compare_distance mode {mode!r}")
        numerator = self._distance(perturbed, predicted, **metric_options)
        denominator = self._distance(control, predicted, **metric_options)
        return float(np.asarray(numerator / denominator).item())

    def bootstrap(
        self, left, right, *, n_bootstrap: int = 100, random_state: int = 0, **metric_options,
    ) -> BootstrapDistance:
        """Resample both groups independently at their original sizes."""
        if n_bootstrap < 1:
            raise ValueError("n_bootstrap must be positive")
        left, right = _paired_cells(left, right, require_finite=self.metric != "ks_test")
        return self._bootstrap(left, right, n_bootstrap, random_state, **metric_options)

    def pairwise(
        self,
        adata: "AnnData",
        *,
        groupby: str,
        groups: Sequence[Hashable] | None = None,
        bootstrap: bool = False,
        n_bootstrap: int = 100,
        random_state: int = 0,
        n_jobs: int = -1,
        **metric_options,
    ) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
        """Return a pairwise matrix, plus a variance matrix when resampling."""
        if self.metric == "classifier_cp":
            raise NotImplementedError("classifier_cp is only supported by onesided_distances")
        axis, indices = group_axis(adata.obs[groupby], groups, index_name=groupby)
        if bootstrap and n_bootstrap < 1:
            raise ValueError("n_bootstrap must be positive")
        distances = self._cell_distances(adata, bootstrap=bootstrap, n_jobs=n_jobs, metric_options=metric_options)
        if distances is None:
            matrix = cell_matrix(adata, obsm_key=self.obsm_key, layer_key=self.layer_key)
            cells = [
                _checked_cells(matrix[indices[label]], require_finite=self.metric != "ks_test")
                for label in axis
            ]
        else:
            cells = [indices[label] for label in axis]
        within = None
        if self.metric in _VALUE_CACHE_METRICS and not bootstrap:
            within = [self._cell_mean(_as_dense(group), **metric_options) for group in cells]
        means = np.zeros((len(axis), len(axis)))
        variances = np.zeros_like(means)
        for i, group in enumerate(cells):
            left = _as_dense(group) if distances is None else group
            # The precomputed partition of a group against itself has an empty
            # complement. pertpy fills the resulting undefined values with zero.
            first = i if bootstrap and distances is None else i + 1
            for j in range(first, len(cells)):
                right = cells[j]
                if distances is None and not bootstrap:
                    right = _as_dense(right)
                if bootstrap:
                    estimate = self._bootstrap(left, right, n_bootstrap, random_state, distances=distances, **metric_options)
                    means[i, j] = means[j, i] = estimate.mean
                    variances[i, j] = variances[j, i] = estimate.variance
                elif within is not None:
                    between = self._cell_mean(left, right, **metric_options)
                    means[i, j] = self._distance_from_group_means(within[i], within[j], between)
                    means[j, i] = self._distance_from_group_means(within[j], within[i], between)
                elif distances is not None:
                    means[i, j] = means[j, i] = self._precomputed_distance(distances, left, right)
                else:
                    means[i, j] = means[j, i] = self._distance(left, right, **metric_options)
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
        n_jobs: int = -1,
        **metric_options,
    ) -> pd.Series | tuple[pd.Series, pd.Series]:
        """Compare each requested group with one selected group in label order."""
        axis, indices = group_axis(adata.obs[groupby], groups, index_name=groupby)
        if selected_group not in indices:
            raise ValueError(f"Group {selected_group!r} is absent from obs[{groupby!r}]")
        if bootstrap and n_bootstrap < 1:
            raise ValueError("n_bootstrap must be positive")
        if self.metric == "classifier_cp":
            if bootstrap:
                raise NotImplementedError("classifier_cp does not support bootstrap")
            observations = adata.obs[groupby]
            reference = observations.eq(selected_group).to_numpy()
            model = LogisticRegression().fit(adata.X[~reference], observations[~reference].to_numpy())
            probabilities = model.predict_proba(adata.X[reference])
            by_label = dict(zip(model.classes_, probabilities.T, strict=True))
            return pd.Series(
                [0.0 if label == selected_group else 1 - by_label[label].mean() for label in axis],
                index=axis, name=f"classifier_cp to {selected_group}", dtype=float,
            )
        distances = self._cell_distances(adata, bootstrap=bootstrap, n_jobs=n_jobs, metric_options=metric_options)
        matrix = cell_matrix(adata, obsm_key=self.obsm_key, layer_key=self.layer_key) if distances is None else None
        selected = indices[selected_group]
        require_finite = self.metric != "ks_test"
        if matrix is not None:
            selected = _as_dense(_checked_cells(matrix[selected], require_finite=require_finite))
        value_cache = self.metric in _VALUE_CACHE_METRICS and not bootstrap
        if value_cache:
            within_selected = self._cell_mean(selected, **metric_options)
        means = pd.Series(index=axis, dtype=float, name=f"{self.metric} to {selected_group}")
        variances = pd.Series(index=axis, dtype=float, name=f"pairwise {self.metric} variance to {selected_group}")
        for label in axis:
            if label == selected_group and (not bootstrap or distances is not None):
                means.loc[label] = 0.0
                continue
            cells = indices[label] if matrix is None else _checked_cells(matrix[indices[label]], require_finite=require_finite)
            if bootstrap:
                estimate = self._bootstrap(cells, selected, n_bootstrap, random_state, distances=distances, **metric_options)
                means.loc[label], variances.loc[label] = estimate
            elif value_cache:
                cells = _as_dense(cells)
                means.loc[label] = self._distance_from_group_means(
                    self._cell_mean(cells, **metric_options),
                    within_selected,
                    self._cell_mean(cells, selected, **metric_options),
                )
            elif distances is not None:
                means.loc[label] = self._precomputed_distance(distances, cells, selected)
            else:
                means.loc[label] = self._distance(_as_dense(cells), selected, **metric_options)
        return (means, variances.fillna(0)) if bootstrap else means
