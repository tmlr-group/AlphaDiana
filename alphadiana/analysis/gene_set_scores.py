"""Score measured gene sets per cell and plot grouped score summaries."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy import sparse

from alphadiana.analysis._expression_design import selected_expression
from alphadiana.analysis.drug_interactions import load_interaction_gene_sets
from alphadiana.analysis.gene_set_enrichment import (
    GeneSets,
    _select_gene_sets,
    load_chembl_gene_sets,
)

if TYPE_CHECKING:
    from anndata import AnnData
    from scanpy.plotting.legacy import DotPlot

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _weighted_expression(expression, weights: pd.DataFrame) -> np.ndarray:
    if not sparse.issparse(expression):
        return np.dot(expression, weights)
    sparse_weights = sparse.csr_array(weights.to_numpy())
    values = np.empty(
        (expression.shape[0], sparse_weights.shape[1]),
        dtype=np.result_type(expression.dtype, sparse_weights.dtype),
    )
    for start in range(0, expression.shape[0], 4096):
        values[start : start + 4096] = (
            expression[start : start + 4096] @ sparse_weights
        ).toarray()
    return values


def score_gene_sets(
    adata: AnnData,
    *,
    gene_sets: GeneSets | Mapping[str, GeneSets] | None = None,
    nested: bool = False,
    categories: str | Sequence[str] | None = None,
    layer: str | None = None,
    method: Literal["mean", "seurat"] = "mean",
    n_bins: int = 25,
    ctrl_size: int = 50,
    random_state: int | np.random.Generator | None = 0,
    key_added: str = "gene_set_scores",
) -> pd.DataFrame:
    """Store per-cell mean or expression-matched gene-set scores on the cell axis."""
    if not adata.n_obs:
        raise ValueError("Provide at least one cell")
    _, expression = selected_expression(adata, layer=layer, mask=None)
    if method not in ("mean", "seurat"):
        raise ValueError("Choose mean or seurat scoring")
    if method == "seurat" and (n_bins < 2 or ctrl_size < 1):
        raise ValueError("Seurat scoring needs at least two bins and one control gene")
    names = adata.var_names
    catalog = _select_gene_sets(gene_sets, categories, nested)
    present = {}
    for name, members in catalog.items():
        if isinstance(members, (str, Mapping)):
            raise TypeError(f"Gene set {name!r} must contain a sequence of gene names")
        matches = names.isin(members)
        if matches.any():
            present[name] = matches
    weights = pd.DataFrame(present, index=names)
    weights = weights / weights.sum()
    scores = _weighted_expression(expression, weights)
    if method == "seurat":
        scores -= _score_control_background(
            expression, names, present, n_bins, ctrl_size, random_state
        )

    labels = list(present)
    metadata = pd.DataFrame(
        {
            "genes": ["|".join(names[present[name]]) for name in labels],
            "all_genes": ["|".join(catalog[name]) for name in labels],
        },
        index=pd.Index(labels, name="gene_set", dtype=str),
    )
    adata.obsm[key_added] = scores
    adata.uns[key_added] = {"gene_sets": metadata, "method": method, "layer": layer}
    return pd.DataFrame(scores, index=adata.obs_names, columns=labels)


def _score_control_background(
    expression, names, present, n_bins, ctrl_size, random_state
):
    if sparse.issparse(expression):
        mean = (
            np.asarray(expression.sum(axis=0, dtype=np.float64)).ravel()
            / expression.shape[0]
        )
    else:
        mean = np.nanmean(expression, axis=0)
    items = int(np.round(len(mean) / (n_bins - 1)))
    if items:
        bins = (pd.Series(mean).rank(method="min") // items).to_numpy()
    else:
        # The original floor division by zero puts all ranked genes in one bin.
        bins = np.zeros(len(mean))
    rng = np.random.default_rng(random_state)
    controls = {}
    for label in np.unique(bins):
        mask = bins == label
        choices = np.flatnonzero(mask)
        rng.shuffle(choices)
        mask[choices[ctrl_size:]] = False
        controls[label] = mask
    control_weights = pd.DataFrame(controls, index=names)
    control_weights = control_weights / control_weights.sum()
    profiles = _weighted_expression(expression, control_weights)
    memberships = {
        name: np.isin(control_weights.columns, np.unique(bins[mask]))
        for name, mask in present.items()
    }
    weights = pd.DataFrame(memberships, index=control_weights.columns)
    return np.dot(profiles, weights / weights.sum())


def plot_gene_set_scores(
    adata: AnnData,
    *,
    groupby: str,
    gene_sets: Mapping[str, GeneSets] | None = None,
    source: Literal["chembl", "dgidb", "pharmgkb"] | None = None,
    category_name: str | None = None,
    categories: str | Sequence[str] | None = None,
    key: str = "gene_set_scores",
    ax=None,
    swap_axes: bool = True,
    save: str | Path | None = None,
    show: bool = False,
    **kwargs,
) -> DotPlot:
    """Return a grouped Scanpy dotplot from saved cell-aligned scores.

    DGIdb and PharmGKB group the saved score columns by label. The same
    label can appear in several source categories with different gene lists.
    """
    import scanpy as sc
    from anndata import AnnData

    if source not in (None, "chembl", "dgidb", "pharmgkb"):
        raise ValueError(f"Unknown gene-set source: {source!r}")
    uses_interactions = source in ("dgidb", "pharmgkb")
    if gene_sets is not None and (source is not None or category_name is not None):
        raise ValueError("Pass explicit gene_sets or select an automatic source")
    if category_name is not None and not uses_interactions:
        raise ValueError("category_name applies to DGIdb and PharmGKB")
    metadata = adata.uns[key]["gene_sets"]
    names = metadata.index
    if gene_sets is None:
        gene_sets = (
            load_interaction_gene_sets(source, category_name=category_name)
            if uses_interactions
            else load_chembl_gene_sets()
        )
    selected = [categories] if isinstance(categories, str) else categories
    selected = list(gene_sets) if selected is None else selected
    groups = {
        category: names[names.isin(gene_sets[category])].tolist()
        for category in selected
    }
    groups = {category: members for category, members in groups.items() if members}
    if not uses_interactions:
        for category, members in groups.items():
            for member in members:
                scored_genes = set(metadata.at[member, "all_genes"].split("|"))
                if scored_genes != set(gene_sets[category][member]):
                    raise ValueError(
                        f"Gene set {member!r} in {category!r} does not match its saved score"
                    )
    if not groups:
        raise ValueError("None of the requested categories has scored gene sets")
    scores = AnnData(
        X=adata.obsm[key],
        obs=adata.obs.copy(),
        var=pd.DataFrame(index=names),
    )
    plot = sc.pl.legacy.dotplot(
        scores,
        groups,
        groupby=groupby,
        swap_axes=swap_axes,
        ax=ax,
        return_fig=True,
        show=False,
        **kwargs,
    )
    if save is not None:
        plot.savefig(str(save))
    if show:
        plot.show()
    return plot
