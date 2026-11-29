"""Compare precomputed signed expression signatures with weighted connectivity."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.sparse import issparse

if TYPE_CHECKING:
    from anndata import AnnData

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _get_signature_genes(adata: AnnData, gene_symbols_key: str | None) -> np.ndarray:
    raw_genes: pd.Index | pd.Series
    if gene_symbols_key is None:
        raw_genes = adata.var_names
    else:
        var = adata.var
        if gene_symbols_key not in var:
            raise ValueError(
                f"Column {gene_symbols_key!r} does not exist in the .var attribute."
            )
        raw_genes = var[gene_symbols_key]

    if pd.isna(raw_genes).any():
        raise ValueError(
            "Gene identifiers used for signature matching must not be missing."
        )
    genes = pd.Index(raw_genes.astype(str))
    if genes.has_duplicates:
        duplicates = genes[genes.duplicated()].unique().tolist()
        raise ValueError(
            f"Gene identifiers used for signature matching must be unique; found {duplicates!r}."
        )
    return genes.to_numpy()


def _prepare_query_signature(
    query_signature: Mapping[str, float] | pd.Series | None,
    up_genes: Sequence[str] | None,
    down_genes: Sequence[str] | None,
) -> pd.Series:
    if query_signature is not None and (up_genes is not None or down_genes is not None):
        raise ValueError(
            "Pass either `query_signature` or `up_genes`/`down_genes`, not both."
        )

    if query_signature is not None:
        if isinstance(query_signature, pd.Series):
            signature = query_signature.astype(float).copy()
        else:
            signature = pd.Series(dict(query_signature), dtype=float)
    else:
        up = (
            [up_genes]
            if isinstance(up_genes, str)
            else ([] if up_genes is None else list(up_genes))
        )
        down = (
            [down_genes]
            if isinstance(down_genes, str)
            else ([] if down_genes is None else list(down_genes))
        )
        up = [str(gene) for gene in up]
        down = [str(gene) for gene in down]
        if len(up) != len(set(up)):
            raise ValueError("`up_genes` must not contain duplicate genes.")
        if len(down) != len(set(down)):
            raise ValueError("`down_genes` must not contain duplicate genes.")

        values: dict[str, float] = {}
        for gene in up:
            values[gene] = 1.0
        for gene in down:
            if gene in values:
                raise ValueError(
                    f"Gene {gene!r} occurs in both `up_genes` and `down_genes`."
                )
            values[gene] = -1.0
        signature = pd.Series(values, dtype=float)

    if pd.isna(signature.index).any():
        raise ValueError("Query gene identifiers must not be missing.")
    signature.index = signature.index.astype(str)
    if signature.index.has_duplicates:
        duplicates = signature.index[signature.index.duplicated()].unique().tolist()
        raise ValueError(
            f"Query gene identifiers must be unique; found {duplicates!r}."
        )
    if not np.isfinite(signature.to_numpy(dtype=float)).all():
        raise ValueError("Query signature values must be finite.")
    signature = signature[signature != 0]
    if signature.empty:
        raise ValueError("The query signature must contain at least one non-zero gene.")
    return signature


def _weighted_enrichment_score(
    values: np.ndarray, hits: np.ndarray, order: np.ndarray
) -> float:
    n_hits = int(hits.sum())
    n_misses = len(hits) - n_hits
    if n_hits == 0 or n_misses == 0:
        raise ValueError(
            "Weighted enrichment requires at least one hit and one non-hit gene."
        )

    ranked_values = values[order]
    ranked_hits = hits[order]
    ranked_weights = np.abs(ranked_values)
    max_hit_weight = ranked_weights[ranked_hits].max()
    if max_hit_weight == 0:
        return 0.0

    tie_starts = np.r_[0, np.flatnonzero(ranked_values[1:] != ranked_values[:-1]) + 1]
    hits_per_rank = np.add.reduceat(ranked_hits, tie_starts, dtype=np.int64)
    misses_per_rank = np.diff(np.r_[tie_starts, len(hits)]) - hits_per_rank
    # Count ties before applying weights so their feature order cannot shift the score.
    weights = np.zeros(len(tie_starts), dtype=float)
    np.divide(
        ranked_weights[tie_starts],
        max_hit_weight,
        out=weights,
        where=hits_per_rank > 0,
    )
    weights *= hits_per_rank
    running = np.cumsum(weights) / weights.sum() - np.cumsum(misses_per_rank) / n_misses
    running[-1] = 0.0
    max_score = float(running.max())
    min_score = float(running.min())
    # The positive excursion wins ties, including roundoff at equal excursions.
    return max_score if max_score + 8 * np.finfo(float).eps >= -min_score else min_score


def _cmap_connectivity(
    values: np.ndarray, up_mask: np.ndarray, down_mask: np.ndarray
) -> float:
    order = np.argsort(values, kind="mergesort")[::-1]
    es_up = (
        _weighted_enrichment_score(values, up_mask, order)
        if up_mask.any()
        else float("nan")
    )
    es_down = (
        _weighted_enrichment_score(values, down_mask, order)
        if down_mask.any()
        else float("nan")
    )

    if up_mask.any() and down_mask.any():
        if np.sign(es_up) == np.sign(es_down):
            return 0.0
        return float((es_up - es_down) / 2.0)
    if up_mask.any():
        return es_up
    return float(-es_down)


def signature_reversal(
    adata: AnnData,
    query_signature: Mapping[str, float] | pd.Series | None = None,
    *,
    up_genes: Sequence[str] | None = None,
    down_genes: Sequence[str] | None = None,
    layer: str | None = None,
    gene_symbols_key: str | None = None,
    min_genes: int = 1,
    key_added: str = "signature_reversal",
) -> pd.DataFrame:
    """Compare signed, control-relative signatures using CMap weighted connectivity.

    Stored scores are the negated connectivity. The calculation groups tied
    effect values and uses only the sign of query effects. Supply one row per
    observed comparison, with a shared set of finite gene effects.
    """

    if min_genes < 1:
        raise ValueError("`min_genes` must be at least 1.")
    if not key_added or "/" in key_added:
        raise ValueError("`key_added` must be a nonempty H5AD key without slashes.")

    matrix = adata.X if layer is None else adata.layers[layer]
    if matrix is None or not matrix.shape[1] or matrix.dtype.kind not in "fiu":
        raise ValueError("Signature matrix must contain at least one numeric variable.")
    if issparse(matrix):
        matrix = matrix.tocsr()
    genes = _get_signature_genes(adata, gene_symbols_key)
    query = _prepare_query_signature(query_signature, up_genes, down_genes)
    aligned_query = query.reindex(genes).to_numpy(dtype=float)
    present = np.isfinite(aligned_query)
    n_present = int(present.sum())
    if n_present < min_genes:
        raise ValueError(
            f"Only {n_present} query genes are present in `adata`; at least {min_genes} are required."
        )

    up_mask = aligned_query > 0
    down_mask = aligned_query < 0
    if (query > 0).any() and not up_mask.any():
        raise ValueError("None of the query-up genes are present in `adata`.")
    if (query < 0).any() and not down_mask.any():
        raise ValueError("None of the query-down genes are present in `adata`.")

    connectivity_scores = np.empty(adata.n_obs, dtype=float)
    for idx in range(adata.n_obs):
        row = matrix[idx : idx + 1]
        values = np.asarray(
            row.toarray() if issparse(row) else row, dtype=float
        ).ravel()
        if not np.isfinite(values).all():
            raise ValueError(
                f"Signature {adata.obs_names[idx]!r} contains non-finite values."
            )
        connectivity_scores[idx] = _cmap_connectivity(values, up_mask, down_mask)

    score_key = f"{key_added}_score"
    connectivity_key = f"{key_added}_connectivity"
    rank_key = f"{key_added}_rank"
    reversal_scores = -connectivity_scores
    result = pd.DataFrame(
        {score_key: reversal_scores, connectivity_key: connectivity_scores},
        index=adata.obs_names,
    )
    result[rank_key] = (
        result[score_key].rank(ascending=False, method="min").astype("Int64")
    )
    adata.obs[[score_key, connectivity_key, rank_key]] = result
    adata.uns[key_added] = {
        "score_key": score_key,
        "connectivity_key": connectivity_key,
        "rank_key": rank_key,
        "method": "cmap_wtcs",
        "layer": layer,
        "gene_symbols_key": gene_symbols_key,
        "min_genes": min_genes,
        "query_signature": query.rename("value").rename_axis("gene").to_frame(),
        "up_genes": query.index[query > 0].tolist(),
        "down_genes": query.index[query < 0].tolist(),
        "matched_genes": genes[present].tolist(),
        "n_query_genes": len(query),
        "n_matched_genes": n_present,
        "n_matched_up_genes": int(up_mask.sum()),
        "n_matched_down_genes": int(down_mask.sum()),
    }
    return result
