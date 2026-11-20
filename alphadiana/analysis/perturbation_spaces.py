"""Summarize observed perturbations as profiles and compare their clusters."""

from __future__ import annotations

import logging
from collections.abc import Hashable, Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.sparse import issparse

from alphadiana.analysis._cell_grouping import carry_constant_obs, cell_matrix
from alphadiana.analysis.group_distances import GroupDistance

if TYPE_CHECKING:
    from anndata import AnnData
    from sklearn.base import ClusterMixin

logger = logging.getLogger(__name__)


# Profile construction follows pertpy 9829c1a2 (MIT).
def _profiles(
    obs: pd.DataFrame, target_col: str, labels: Sequence[Hashable], matrix: np.ndarray
) -> AnnData:
    from anndata import AnnData

    profiles = AnnData(X=matrix)
    profiles.obs_names = [str(label) for label in labels]
    profiles.obs[target_col] = pd.Categorical(labels)
    carry_constant_obs(profiles, obs, [target_col])
    return profiles


def _with_string_labels(obs: pd.DataFrame, target_col: str) -> pd.DataFrame:
    labels = obs[target_col]
    names = labels.astype(str).mask(labels.isna())
    if names.nunique() != labels.nunique():
        raise ValueError(f"obs[{target_col!r}] has labels with the same string form")
    return obs.assign(**{target_col: names})


def embedding_space(
    adata: AnnData,
    embedding: Mapping[str, Sequence[float]] | pd.DataFrame,
    *,
    target_col: str = "perturbation",
) -> AnnData:
    """Align externally computed vectors to observation labels in first-seen order."""
    table = (
        embedding
        if isinstance(embedding, pd.DataFrame)
        else pd.DataFrame.from_dict(dict(embedding), orient="index")
    )
    table = table.set_axis(table.index.astype(str))
    if not table.index.is_unique:
        raise ValueError("Embedding labels must be unique when converted to strings")
    obs = _with_string_labels(adata.obs, target_col)
    present = pd.Index(obs[target_col].dropna().unique())
    labels = present.intersection(table.index)
    if labels.empty:
        raise ValueError(
            f"No overlap between obs[{target_col!r}] and the embedding labels"
        )
    missing = present.difference(table.index)
    if len(missing):
        logger.warning(
            "%d perturbations are missing from the embedding and were dropped, e.g. %s.",
            len(missing),
            missing[:5].tolist(),
        )
    return _profiles(
        obs, target_col, labels, table.loc[labels].to_numpy(dtype=float, copy=True)
    )


def centroid_space(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    layer_key: str | None = None,
    embedding_key: str | None = "X_umap",
    keep_obs: bool = True,
) -> AnnData:
    """Return the observed cell nearest each perturbation's mean profile."""
    from anndata import AnnData

    matrix = cell_matrix(
        adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
    )
    groups = adata.obs.groupby(target_col, observed=True).indices
    values = np.empty((len(groups), matrix.shape[1]), dtype=matrix.dtype)
    for index, rows in enumerate(groups.values()):
        ordered = matrix[rows]
        if issparse(ordered):
            ordered = ordered.toarray()
        nearest = np.argmin(np.linalg.norm(ordered - ordered.mean(axis=0), axis=1))
        values[index] = ordered[nearest]
    labels = [str(label) for label in groups]
    result = AnnData(X=values)
    result.obs_names = labels
    result.obs[target_col] = pd.Categorical(labels)
    if keep_obs:
        carry_constant_obs(
            result, _with_string_labels(adata.obs, target_col), [target_col]
        )
    if embedding_key is not None:
        result.obsm[embedding_key] = values
    return result


def distance_space(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    metric: str = "edistance",
    layer_key: str | None = None,
    embedding_key: str | None = None,
    groups: Sequence[Hashable] | None = None,
    **distance_options,
) -> AnnData:
    """Represent each perturbation by its distances to the selected perturbations."""
    distance = GroupDistance(metric, layer_key=layer_key, obsm_key=embedding_key)
    valid = adata.obs[target_col].notna()
    cells = adata[valid].copy() if groups is not None and not valid.all() else adata
    pairwise = distance.pairwise(
        cells, groupby=target_col, groups=groups, **distance_options
    )
    if isinstance(pairwise, tuple):
        pairwise = pairwise[0]
    matrix = pairwise.to_numpy(dtype=float, copy=True)
    result = _profiles(adata.obs, target_col, pairwise.index, matrix)
    result.var_names = result.obs_names.copy()
    result.obsp["distances"] = matrix
    return result


def logistic_regression_space(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    layer_key: str | None = None,
    embedding_key: str | None = None,
    test_split_size: float = 0.2,
    max_iter: int = 1000,
    random_state: int | np.random.Generator | np.random.RandomState | None = 0,
) -> AnnData:
    """Store the one-vs-rest coefficients and held-out accuracy for each label."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import train_test_split

    matrix = cell_matrix(
        adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
    )
    labels = adata.obs[target_col]
    if labels.isna().any():
        raise ValueError(f"obs[{target_col!r}] contains missing labels")
    if isinstance(random_state, np.random.Generator):
        random_state = int(random_state.integers(np.iinfo(np.int32).max))
    estimator = LogisticRegression(
        max_iter=max_iter, class_weight="balanced", random_state=random_state
    )
    perturbations = labels.unique()
    coefficients = []
    scores = []
    for name in perturbations:
        binary = np.where(labels == name, 1, 0)
        train, test, y_train, y_test = train_test_split(
            matrix,
            binary,
            test_size=test_split_size,
            stratify=binary,
            random_state=random_state,
        )
        estimator.fit(train, y_train)
        coefficients.append(estimator.coef_)
        scores.append(estimator.score(test, y_test))
    profiles = _profiles(
        adata.obs, target_col, perturbations, np.concatenate(coefficients, axis=0)
    )
    # The calculated accuracy belongs to the new fitted representation.
    if "classifier_score" in profiles.obs:
        profiles.obs = profiles.obs.drop(columns="classifier_score")
    profiles.obs.insert(1, "classifier_score", scores)
    return profiles


def cluster_space(
    adata: AnnData,
    *,
    method: Literal["k-means", "hdbscan"],
    layer_key: str | None = None,
    embedding_key: str | None = None,
    cluster_key: str | None = None,
    copy: bool | None = None,
    return_estimator: bool = False,
    **estimator_options,
) -> AnnData | tuple[AnnData, ClusterMixin]:
    """Fit K-Means or HDBSCAN and store its categorical labels."""
    if method == "k-means":
        from sklearn.cluster import KMeans

        estimator = KMeans(**estimator_options)
    elif method == "hdbscan":
        from sklearn.cluster import HDBSCAN

        estimator = HDBSCAN(**estimator_options)
    else:
        raise ValueError(f"Unknown clustering method {method!r}")
    if cluster_key is None:
        cluster_key = method
    if copy is None:
        copy = method == "hdbscan"
    if copy:
        adata = adata.copy()
    matrix = cell_matrix(
        adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
    )
    estimator.fit(matrix)
    adata.obs[cluster_key] = pd.Categorical(estimator.labels_)
    return (adata, estimator) if return_estimator else adata


def evaluate_space_clustering(
    adata: AnnData,
    *,
    true_label_col: str,
    cluster_col: str,
    metrics: Sequence[Literal["nmi", "ari", "asw"]] = ("nmi", "ari", "asw"),
    layer_key: str | None = None,
    embedding_key: str | None = None,
    average_method: str = "arithmetic",
    distances: np.ndarray | None = None,
    metric: str = "euclidean",
    sample_size: int | None = None,
    random_state: int | None = None,
) -> dict[str, float]:
    """Compute label agreement and silhouette width under the reference labels."""
    from sklearn.metrics import (
        adjusted_rand_score,
        normalized_mutual_info_score,
        silhouette_score,
    )

    true = adata.obs[true_label_col].to_numpy()
    result = {}
    for name in metrics:
        if name == "nmi":
            result[name] = normalized_mutual_info_score(
                true, adata.obs[cluster_col].to_numpy(), average_method=average_method
            )
        elif name == "ari":
            result[name] = adjusted_rand_score(true, adata.obs[cluster_col].to_numpy())
        elif name == "asw":
            if distances is None:
                matrix = cell_matrix(
                    adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
                )
                distance_metric = metric
            else:
                matrix, distance_metric = distances, "precomputed"
            result[name] = float(
                silhouette_score(
                    matrix,
                    true,
                    metric=distance_metric,
                    sample_size=sample_size,
                    random_state=random_state,
                )
            )
        else:
            raise ValueError(f"Unknown cluster metric {name!r}")
    return result


def transfer_observed_labels(
    adata: AnnData,
    *,
    target_column: str = "perturbation",
    target_val: str = "unknown",
    neighbors_key: str = "neighbors",
    uncertainty_key: str = "perturbation_transfer_uncertainty",
    keep_unresolved: bool = True,
) -> None:
    """Impute from graph neighbors and record entropy.

    Set keep_unresolved=False to reproduce pertpy's first-label choice when all
    known labels have zero weight. Such rows have undefined entropy either way.
    """
    from scipy.sparse import csc_matrix, csr_matrix
    from scipy.stats import entropy

    if neighbors_key not in adata.uns:
        raise ValueError(f"Run neighbors first to create uns[{neighbors_key!r}]")
    if target_column == uncertainty_key:
        raise ValueError("Use a separate observation column for transfer uncertainty")
    labels = _with_string_labels(adata.obs, target_column)[target_column]
    targets = np.flatnonzero(labels.eq(target_val).to_numpy(dtype=bool, na_value=False))
    uncertainty = np.zeros(adata.n_obs)
    if targets.size:
        unique = labels.drop_duplicates()
        encoding = pd.get_dummies(unique, dtype=int)
        known = encoding.drop(columns=target_val)
        if not len(known.columns):
            raise ValueError("Label transfer requires observations with known labels")
        incidence = csr_matrix(known.to_numpy())[pd.Index(unique).get_indexer(labels)]
        graph_key = adata.uns[neighbors_key]["connectivities_key"]
        graph = csc_matrix(adata.obsp[graph_key]).T
        weights = pd.DataFrame(
            (graph[targets] @ incidence).toarray(),
            columns=known.columns,
        )
        uncertainty[targets] = entropy(weights, axis=1)
        if keep_unresolved:
            weights = weights.loc[weights.sum(axis=1).gt(0)]
        labels.iloc[targets[weights.index]] = weights.idxmax(axis=1).to_numpy()

    adata.obs[target_column] = labels
    adata.obs[uncertainty_key] = uncertainty


def nearest_perturbations(
    adata: AnnData,
    query: str,
    *,
    target_col: str = "perturbation",
    n_neighbors: int = 10,
    layer_key: str | None = None,
    embedding_key: str | None = None,
    metric: str = "euclidean",
) -> pd.DataFrame:
    """Rank measured profiles by their distance to one observed query profile."""
    from sklearn.metrics import pairwise_distances

    if n_neighbors < 0:
        raise ValueError("n_neighbors must be non-negative")
    labels = np.asarray(adata.obs.get(target_col, adata.obs_names)).astype(str)
    matches = np.flatnonzero(labels == str(query))
    if matches.size != 1:
        raise ValueError(
            f"Expected one measured profile named {query!r}, got {matches.size}"
        )
    row = matches[0]
    neighbor_distances = adata.uns.get("neighbors", {}).get("distances_key")
    if (
        layer_key is None
        and embedding_key is None
        and "distances" in adata.obsp
        and neighbor_distances != "distances"
    ):
        distances = adata.obsp["distances"][[row]]
        distances = distances.toarray() if issparse(distances) else distances
        distances = np.asarray(distances).ravel()
    else:
        matrix = cell_matrix(
            adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
        )
        distances = pairwise_distances(matrix[[row]], matrix, metric=metric)[0]
    keep = np.arange(len(labels)) != row
    table = pd.DataFrame({"distance": distances[keep]}, index=labels[keep])
    return table.sort_values("distance").head(n_neighbors)


def plot_space_similarity(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    layer_key: str | None = None,
    embedding_key: str | None = None,
    metric: str = "euclidean",
    cmap: str = "viridis",
    **heatmap_options,
):
    """Plot a clustered heatmap from reference distances or profile coordinates."""
    import seaborn as sns
    from sklearn.metrics import pairwise_distances

    labels = adata.obs.get(target_col, adata.obs_names)
    labels = np.asarray(labels).astype(str)
    if layer_key is None and embedding_key is None and "distances" in adata.obsp:
        distances = adata.obsp["distances"]
        if issparse(distances):
            distances = distances.toarray()
    else:
        matrix = cell_matrix(
            adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
        )
        distances = pairwise_distances(matrix, metric=metric)
    return sns.clustermap(
        pd.DataFrame(distances, index=labels, columns=labels),
        cmap=cmap,
        **heatmap_options,
    )
