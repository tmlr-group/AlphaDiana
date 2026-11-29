"""Clustering measurements for a saved single-cell embedding."""

from typing import TYPE_CHECKING

from sklearn.metrics import (
    adjusted_mutual_info_score,
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    normalized_mutual_info_score,
    silhouette_score,
)

if TYPE_CHECKING:
    from anndata import AnnData


def measure_embedding_clusters(
    adata: "AnnData",
    *,
    label_key: str,
    embedding_key: str = "X_emb",
    cluster_key: str = "leiden",
) -> dict[str, float]:
    """Compute BioLLM's six scores for a representation and aligned labels."""
    embedding = adata.obsm[embedding_key]
    clusters = adata.obs[cluster_key]
    labels = adata.obs[label_key]
    if clusters.isna().any() or labels.isna().any():
        raise ValueError(f"obs[{cluster_key!r}] and obs[{label_key!r}] must contain complete labels")
    predicted = clusters.astype(int).to_numpy()
    return {
        "silhouette": float(silhouette_score(embedding, predicted)),
        "ch_index": float(calinski_harabasz_score(embedding, predicted)),
        "db_index": float(davies_bouldin_score(embedding, predicted)),
        "ari": float(adjusted_rand_score(labels, predicted)),
        "nmi": float(normalized_mutual_info_score(labels, predicted)),
        "ami": float(adjusted_mutual_info_score(labels, predicted)),
    }
