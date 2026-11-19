"""Gene-set enrichment testing on observed single-cell marker ranks."""

from collections import ChainMap
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.stats import hypergeom
from statsmodels.stats.multitest import multipletests

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.figure import Figure

GeneSets = Mapping[str, Sequence[str]]
MarkerDirection = Literal["up", "down", "both"]
Correction = Literal["benjamini-hochberg", "bonferroni"]


def _select_gene_sets(gene_sets, categories, nested):
    if isinstance(categories, str):
        categories = [categories]
    selected = (
        dict(gene_sets)
        if categories is None
        else {name: gene_sets[name] for name in categories}
    )
    if nested:
        if any(not isinstance(group, Mapping) for group in selected.values()):
            raise TypeError("Each category must contain a mapping of gene sets")
        selected = dict(ChainMap(*selected.values()))
    return selected


def _measured_gene_sets(gene_sets, universe, categories, nested):
    selected = _select_gene_sets(gene_sets, categories, nested)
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


def gene_set_enrichment(
    adata: "AnnData",
    *,
    gene_sets: GeneSets | Mapping[str, GeneSets],
    categories: str | Sequence[str] | None = None,
    nested: bool = False,
    absolute: bool = False,
    key_added: str = "pertpy_enrichment_gsea",
) -> dict[str, pd.DataFrame]:
    """Run blitzGSEA on each cluster's saved Scanpy marker scores.

    Supply named gene sets or pass `nested=True` for category-to-set mappings.
    When categories contain the same set name, the first category wins.
    `absolute=True` ranks by score magnitude. The original signatures used for
    plotting and a snapshot of the selected sets are saved in `adata.uns`.
    """
    import blitzgsea

    selected = _select_gene_sets(gene_sets, categories, nested)
    targets = {}
    for name, members in selected.items():
        if isinstance(members, (str, Mapping)):
            raise TypeError(f"Gene set {name!r} must contain a sequence of gene names")
        targets[name] = list(members)

    ranks = adata.uns["rank_genes_groups"]
    scores = {}
    tables = {}
    for cluster in ranks["names"].dtype.names:
        signature = pd.DataFrame(
            {"0": ranks["names"][cluster], "1": ranks["scores"][cluster]}
        )
        if absolute:
            signature["1"] = np.absolute(signature["1"])
            signature = signature.sort_values("1", ascending=False)
        tables[cluster] = blitzgsea.gsea(signature, targets)
        scores[cluster] = signature

    adata.uns[key_added] = {"targets": targets, "scores": scores}
    return tables


def plot_gene_set_enrichment(
    adata: "AnnData",
    enrichment: Mapping[str, pd.DataFrame],
    *,
    n: int = 10,
    key: str = "pertpy_enrichment_gsea",
    interactive_plot: bool = False,
    show: bool = False,
) -> dict[str, "Figure"]:
    """Plot up to `n` ranked sets per cluster with at least one result."""
    import blitzgsea

    if n < 1:
        raise ValueError("n must be positive")
    source = adata.uns[key]
    figures = {}
    for cluster, table in enrichment.items():
        if table.empty:
            continue
        fig = blitzgsea.plot.top_table(
            source["scores"][cluster],
            source["targets"],
            table,
            n=min(n, len(table)),
            interactive_plot=interactive_plot,
        )
        fig.suptitle(cluster)
        if show:
            fig.show()
        figures[cluster] = fig
    return figures
