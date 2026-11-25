"""Prepare Milo neighborhood annotations, overlap graphs, and figures."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from alphadiana.analysis.milo_abundance import _memberships

if TYPE_CHECKING:
    from pathlib import Path

    from anndata import AnnData
    from matplotlib.figure import Figure

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def annotate_milo_neighborhoods(
    cells: AnnData, neighborhoods: AnnData, *, annotation: str
) -> pd.DataFrame:
    """Store category proportions and the most common label per neighborhood."""
    labels = cells.obs[annotation]
    if pd.api.types.is_numeric_dtype(labels):
        raise ValueError("Neighborhood labels must be categorical")
    dummies = pd.get_dummies(labels)
    if dummies.shape[1] == 0:
        raise ValueError("The annotation column contains no labels")
    memberships = _memberships(cells, neighborhoods)
    counts = (memberships.T @ csr_matrix(dummies.to_numpy())).toarray()
    with np.errstate(invalid="ignore"):
        values = counts / counts.sum(axis=1, keepdims=True)
    fractions = pd.DataFrame(
        values, index=neighborhoods.var_names, columns=dummies.columns
    )
    has_label = fractions.notna().any(axis=1)
    neighborhoods.var["nhood_annotation"] = fractions.loc[has_label].idxmax(axis=1)
    neighborhoods.var["nhood_annotation_frac"] = fractions.max(axis=1)
    neighborhoods.varm["frac_annotation"] = values
    neighborhoods.uns["annotation_labels"] = fractions.columns.tolist()
    neighborhoods.uns["annotation_obs"] = annotation
    return fractions


def annotate_milo_neighborhoods_continuous(
    cells: AnnData, neighborhoods: AnnData, *, annotation: str
) -> pd.Series:
    """Store the mean of a numeric observation column in each neighborhood."""
    values = cells.obs[annotation]
    if not pd.api.types.is_numeric_dtype(values):
        raise ValueError("Continuous annotations require a numeric observation column")
    memberships = _memberships(cells, neighborhoods)
    numbers = values.to_numpy(na_value=np.nan)
    if numbers.dtype == np.dtype(object):
        numbers = values.to_numpy(dtype=float, na_value=np.nan)
    sums = (memberships.T @ csr_matrix(numbers).T).toarray().ravel()
    average = sums / np.asarray(memberships.sum(axis=0)).ravel()
    name = f"nhood_{annotation}"
    neighborhoods.var[name] = average
    return neighborhoods.var[name]


def build_milo_neighborhood_graph(
    cells: AnnData, neighborhoods: AnnData, *, basis: str = "X_umap"
) -> None:
    """Store center positions and the sparse shared-cell graph on the neighborhood axis."""
    memberships = _memberships(cells, neighborhoods)
    centers = neighborhoods.var["index_cell"].tolist()
    positions = cells[centers].obsm[basis]
    if isinstance(positions, pd.DataFrame):
        positions = positions.to_numpy()
    overlap = memberships.T @ memberships
    overlap.setdiag(0)
    overlap.eliminate_zeros()
    neighborhoods.varm["X_milo_graph"] = positions
    neighborhoods.var["Nhood_size"] = np.asarray(memberships.sum(axis=0)).ravel()
    neighborhoods.varp["nhood_connectivities"] = overlap
    neighborhoods.uns["nhood"] = {
        "connectivities_key": "nhood_connectivities",
        "distances_key": "",
    }


def plot_milo_neighborhood(
    cells: AnnData,
    index: int,
    *,
    basis: str = "X_umap",
    size: float = 30,
    title: str | None = None,
    color_map=None,
    palette=None,
    ax=None,
    save: str | Path | None = None,
    show: bool = False,
    **kwargs,
) -> Figure:
    """Show cell membership for one column of the saved neighborhood matrix."""
    import scanpy as sc
    from anndata import AnnData

    memberships = csr_matrix(cells.obsm["nhoods"])
    labels = memberships[:, index].toarray().ravel()
    plot_data = AnnData(
        obs=cells.obs.assign(Nhood=labels),
        obsm=dict(cells.obsm),
        obsp=dict(cells.obsp),
        uns=dict(cells.uns),
    )
    if kwargs.get("use_raw") and cells.raw is not None:
        plot_data.raw = cells.raw.to_adata()
    figure = sc.pl.legacy.embedding(
        plot_data,
        basis,
        color="Nhood",
        size=size,
        title=f"Nhood{index}" if title is None else title,
        color_map=color_map,
        palette=palette,
        ax=ax,
        return_fig=ax is None,
        show=False,
        **kwargs,
    )
    if ax is not None:
        figure = ax.get_figure(root=True)
    if save is not None:
        figure.savefig(save)
    if show:
        figure.show()
    return figure


def milo_abundance_plot_data(
    neighborhoods: AnnData, *, padj_threshold: float = 0.1, min_logfc: float = 0
) -> AnnData:
    """Return the neighborhood graph in overlay order with masked log fold changes."""
    data = neighborhoods.T.copy()
    if "Nhood_size" not in data.obs:
        raise KeyError("Run build_milo_neighborhood_graph before preparing the plot")
    logfc = data.obs["logFC"]
    return _order_milo_graph(
        data, logfc, data.obs["SpatialFDR"], padj_threshold, min_logfc
    )


def milo_expression_plot_data(
    neighborhoods: AnnData,
    results: pd.DataFrame,
    *,
    gene: str,
    padj_threshold: float = 0.1,
    min_logfc: float = 0,
) -> AnnData:
    """Return the neighborhood graph colored by one gene's spatially adjusted test."""
    data = neighborhoods.T.copy()
    if "Nhood_size" not in data.obs:
        raise KeyError("Run build_milo_neighborhood_graph before preparing the plot")
    selected = results.loc[results["variable"].eq(gene)].set_index("nhood")
    if selected.empty:
        raise KeyError(f"Gene {gene!r} was not present in the neighborhood results")
    if not selected.index.isin(data.obs_names).any():
        raise ValueError("The expression table has no matching neighborhood names")
    selected = selected.reindex(data.obs_names)
    return _order_milo_graph(
        data,
        selected["log_fc"].astype(float),
        selected["pval_corrected_across_nhoods"],
        padj_threshold,
        min_logfc,
    )


def _order_milo_graph(data, logfc, spatial_fdr, padj_threshold, min_logfc):
    abs_logfc = logfc.abs()
    hide = (spatial_fdr > padj_threshold) | (abs_logfc < min_logfc)
    masked = logfc.mask(hide.fillna(False))
    data.obs["graph_color"] = masked
    data.obs["abs_logFC"] = abs_logfc.where(masked.notna())
    order = data.obs.sort_values("abs_logFC", na_position="first").index
    return data[order].copy()


def plot_milo_abundance_graph(
    neighborhoods: AnnData,
    *,
    padj_threshold: float = 0.1,
    min_logfc: float = 0,
    min_size: float = 10,
    plot_edges: bool = False,
    title: str = "DA log-Fold Change",
    color_map=None,
    ax=None,
    show: bool = False,
    **kwargs,
) -> Figure:
    """Plot neighborhood size, spatial significance and differential abundance."""
    data = milo_abundance_plot_data(
        neighborhoods, padj_threshold=padj_threshold, min_logfc=min_logfc
    )
    return _plot_milo_graph(
        data,
        min_size=min_size,
        plot_edges=plot_edges,
        title=title,
        color_map=color_map,
        ax=ax,
        show=show,
        **kwargs,
    )


def plot_milo_expression_graph(
    neighborhoods: AnnData,
    results: pd.DataFrame,
    *,
    gene: str,
    padj_threshold: float = 0.1,
    min_logfc: float = 0,
    min_size: float = 10,
    plot_edges: bool = False,
    title: str | None = None,
    color_map=None,
    ax=None,
    show: bool = False,
    **kwargs,
) -> Figure:
    """Plot one gene's neighborhood log fold changes on the shared graph."""
    data = milo_expression_plot_data(
        neighborhoods,
        results,
        gene=gene,
        padj_threshold=padj_threshold,
        min_logfc=min_logfc,
    )
    return _plot_milo_graph(
        data,
        min_size=min_size,
        plot_edges=plot_edges,
        title=f"miloDE logFC for {gene}" if title is None else title,
        color_map=color_map,
        ax=ax,
        show=show,
        **kwargs,
    )


def _plot_milo_graph(
    data, *, min_size, plot_edges, title, color_map, ax, show, **kwargs
):
    import scanpy as sc

    color_limit = data.obs["graph_color"].abs().max()
    fig = sc.pl.legacy.embedding(
        data,
        "X_milo_graph",
        color="graph_color",
        cmap=color_map or "RdBu_r",
        size=data.obs["Nhood_size"] * min_size,
        edges=plot_edges,
        neighbors_key="nhood",
        sort_order=False,
        frameon=False,
        vmax=color_limit,
        vmin=-color_limit,
        title=title,
        ax=ax,
        return_fig=ax is None,
        show=False,
        **kwargs,
    )
    if ax is not None:
        fig = ax.get_figure(root=True)
    if show:
        fig.show()
    return fig


def plot_milo_annotation_graph(
    neighborhoods: AnnData,
    *,
    annotation: str = "nhood_annotation",
    min_size: float = 10,
    plot_edges: bool = False,
    title: str | None = None,
    palette=None,
    ax=None,
    show: bool = False,
    **kwargs,
) -> Figure:
    """Color the neighborhood overlap graph by a categorical annotation."""
    import scanpy as sc

    data = neighborhoods.T.copy()
    if "Nhood_size" not in data.obs:
        raise KeyError("Run build_milo_neighborhood_graph before plotting annotations")
    data.obs["graph_color"] = data.obs[annotation].astype("category")
    fig = sc.pl.legacy.embedding(
        data,
        "X_milo_graph",
        color="graph_color",
        size=data.obs["Nhood_size"] * min_size,
        edges=plot_edges,
        neighbors_key="nhood",
        sort_order=False,
        frameon=False,
        title=annotation if title is None else title,
        palette=palette,
        ax=ax,
        return_fig=ax is None,
        show=False,
        **kwargs,
    )
    if ax is not None:
        fig = ax.get_figure(root=True)
    if show:
        fig.show()
    return fig


def milo_count_plot_data(
    neighborhoods: AnnData,
    *,
    condition: str,
    subset_neighborhoods: list[str] | None = None,
) -> pd.DataFrame:
    """Return sample IDs, condition values and the raw and log1p counts."""
    labels = neighborhoods.obs[condition]
    if labels.dtype == object:
        labels = labels.astype("category")
    metadata = pd.DataFrame(
        {"sample_id": neighborhoods.obs_names, "condition": labels.array}
    )
    selected = (
        neighborhoods
        if subset_neighborhoods is None
        else neighborhoods[:, subset_neighborhoods]
    )
    counts = csr_matrix(selected.X).T.toarray()
    long = pd.DataFrame(counts, columns=selected.obs_names).melt(
        var_name="sample_id", value_name="n_cells"
    )
    data = long.merge(metadata, on="sample_id", validate="many_to_one")
    data["log_n_cells"] = np.log1p(data["n_cells"])
    return data


def plot_milo_counts(
    neighborhoods: AnnData,
    *,
    condition: str,
    subset_neighborhoods: list[str] | None = None,
    log_counts: bool = False,
    ax=None,
    show: bool = False,
) -> Figure:
    """Plot sample counts grouped by a sample-level condition."""
    import matplotlib.pyplot as plt
    import seaborn as sns

    data = milo_count_plot_data(
        neighborhoods, condition=condition, subset_neighborhoods=subset_neighborhoods
    )
    if ax is None:
        _, ax = plt.subplots()
    column = "log_n_cells" if log_counts else "n_cells"
    sns.boxplot(data=data, x="condition", y=column, color="lightblue", ax=ax)
    sns.stripplot(data=data, x="condition", y=column, color="black", s=3, ax=ax)
    ax.set(xlabel=condition, ylabel="log(# cells + 1)" if log_counts else "# cells")
    ax.tick_params(axis="x", rotation=90)
    if show:
        ax.figure.show()
    return ax.figure


def plot_milo_abundance_by_annotation(
    neighborhoods: AnnData,
    *,
    cells: AnnData | None = None,
    annotation: str = "nhood_annotation",
    padj_threshold: float = 0.1,
    subset_labels: list[str] | None = None,
    palette=None,
    ax=None,
    show: bool = False,
) -> Figure:
    """Plot fold changes by label, using the cell palette when supplied."""
    import matplotlib.pyplot as plt
    import seaborn as sns

    data = neighborhoods.var[[annotation, "logFC", "SpatialFDR"]].dropna(
        subset=[annotation]
    )
    data = data.loc[data[annotation] != "nan"].copy()
    if subset_labels is not None:
        data = data[data[annotation].isin(subset_labels)]
    data["is_signif"] = data["SpatialFDR"] < padj_threshold
    order = (
        data.groupby(annotation, observed=True)["logFC"].median().sort_values().index
    )
    if ax is None:
        _, ax = plt.subplots()
    source = neighborhoods.uns.get("annotation_obs")
    if palette is None and cells is not None and source in cells.obs:
        labels = cells.obs[source]
        colors = cells.uns.get(f"{source}_colors")
        if isinstance(labels.dtype, pd.CategoricalDtype) and colors is not None:
            cell_palette = dict(zip(labels.cat.categories, colors, strict=False))
            if all(label in cell_palette for label in order):
                palette = cell_palette
    sns.violinplot(
        data=data,
        y=annotation,
        x="logFC",
        order=order,
        inner=None,
        orient="h",
        palette=palette,
        linewidth=0,
        density_norm="width",
        ax=ax,
    )
    sns.stripplot(
        data=data,
        y=annotation,
        x="logFC",
        order=order,
        size=2,
        hue="is_signif",
        palette=["grey", "black"],
        orient="h",
        alpha=0.5,
        ax=ax,
    )
    ax.legend(
        loc="upper left",
        title=f"< {int(padj_threshold * 100)}% SpatialFDR",
        bbox_to_anchor=(1, 1),
        frameon=False,
    )
    ax.axvline(x=0, color="black", linestyle="--")
    if show:
        ax.figure.show()
    return ax.figure
