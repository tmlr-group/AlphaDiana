"""Overrepresentation testing on observed single-cell marker lists."""

from collections import ChainMap
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.stats import hypergeom
from statsmodels.stats.multitest import multipletests

if TYPE_CHECKING:
    from anndata import AnnData

GeneSets = Mapping[str, Sequence[str]]
MarkerDirection = Literal["up", "down", "both"]
Correction = Literal["benjamini-hochberg", "bonferroni"]


def _measured_gene_sets(gene_sets, universe, categories, nested):
    if isinstance(categories, str):
        categories = [categories]
    selected = (
        gene_sets
        if categories is None
        else {name: gene_sets[name] for name in categories}
    )
    if nested:
        if any(not isinstance(group, Mapping) for group in selected.values()):
            raise TypeError("Each category must contain a mapping of gene sets")
        selected = dict(ChainMap(*selected.values()))
    measured = {}
    for name, members in selected.items():
        if isinstance(members, (str, Mapping)):
            raise TypeError(f"Gene set {name!r} must contain a sequence of gene names")
        overlap = universe.intersection(members)
        if overlap:
            measured[name] = overlap
    return measured


def gene_set_overrepresentation(
    adata: "AnnData",
    *,
    gene_sets: GeneSets | Mapping[str, GeneSets],
    categories: str | Sequence[str] | None = None,
    nested: bool = False,
    padj_threshold: float = 0.05,
    direction: MarkerDirection = "both",
    corr_method: Correction = "benjamini-hochberg",
) -> dict[str, pd.DataFrame]:
    """Test named gene sets against Scanpy's stored marker genes per cluster.

    The measured genes in `adata.var_names` form the universe. Select markers
    with a saved adjusted p-value strictly below the threshold. Filter their
    score sign for `direction="up"` or `direction="down"`. Correct p-values
    over the overlapping gene sets within each cluster, then sort by the
    adjusted p-value. Set `nested=True` for category-to-gene-set mappings.
    """
    if direction not in ("up", "down", "both"):
        raise ValueError(f"Unknown marker direction: {direction!r}")
    if corr_method not in ("benjamini-hochberg", "bonferroni"):
        raise ValueError(f"Unknown correction method: {corr_method!r}")
    universe = set(adata.var_names)
    measured = _measured_gene_sets(gene_sets, universe, categories, nested)
    group_sizes = np.array(
        [len(members) for members in measured.values()], dtype=np.int64
    )
    ranks = adata.uns["rank_genes_groups"]
    if (
        ranks.get("params", {}).get("use_raw", False)
        and adata.raw is not None
        and set(adata.raw.var_names) != universe
    ):
        raise ValueError(
            "Saved marker ranks use a different gene universe in adata.raw"
        )

    tables = {}
    for cluster in ranks["names"].dtype.names:
        significant = ranks["pvals_adj"][cluster] < padj_threshold
        if direction == "up":
            significant &= ranks["scores"][cluster] > 0
        elif direction == "down":
            significant &= ranks["scores"][cluster] < 0
        markers = set(ranks["names"][cluster][significant])
        if not markers <= universe:
            raise ValueError(
                f"Significant markers for cluster {cluster!r} lie outside adata.var_names"
            )
        intersections = np.array(
            [len(group & markers) for group in measured.values()], dtype=np.int64
        )
        pairs, inverse = np.unique(
            np.column_stack((intersections, group_sizes)),
            axis=0,
            return_inverse=True,
        )
        probabilities = np.asarray(
            hypergeom.sf(pairs[:, 0] - 1, len(universe), len(markers), pairs[:, 1])
        )
        pvalues = probabilities[inverse.reshape(-1)]
        if corr_method == "benjamini-hochberg":
            adjusted = (
                multipletests(pvalues, method="fdr_bh")[1] if pvalues.size else pvalues
            )
        else:
            adjusted = np.minimum(pvalues * len(pvalues), 1.0)
        table = pd.DataFrame(
            {
                "intersection": intersections,
                "gene_group": group_sizes,
                "markers": len(markers),
                "universe": len(universe),
                "pvals": pvalues,
                "pvals_adj": adjusted,
            },
            index=list(measured),
        )
        tables[cluster] = table.sort_values("pvals_adj")
    return tables
