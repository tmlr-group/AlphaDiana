"""Prepare lineage tree and UMAP figures for tascCODA composition."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from alphadiana.analysis.cell_type_composition import (
    _check_composition_axes,
    _effect_key,
)
from alphadiana.analysis.tasccoda import _collapse_lineage

if TYPE_CHECKING:
    from anndata import AnnData
    from ete4 import Tree
    from ete4.treeview import TreeStyle
    from matplotlib.figure import Figure

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _figure_tree(fitted: AnnData, tree: str | Tree | None) -> Tree:
    from ete4 import Tree

    if tree is None:
        tree = fitted.uns["scCODA_params"]["tree_newick"]
    return Tree(tree, parser=1) if isinstance(tree, str) else tree.copy()


def tasccoda_tree_effect_data(
    fitted: AnnData, *, covariate: str, tree: str | Tree | None = None
) -> pd.DataFrame:
    """Return stored effects, branch distances and leaf order on the requested tree."""
    phylogeny = _figure_tree(fitted, tree)
    _collapse_lineage(phylogeny)
    return _tree_effect_data(fitted, covariate, phylogeny)


def _tree_effect_data(fitted, covariate, tree):
    _check_composition_axes(fitted)
    params = fitted.uns["scCODA_params"]
    if "node_df" not in params:
        raise ValueError("Fit a tascCODA model before plotting node effects")
    summary = params["node_df"].set_index(["Covariate", "Node"])
    node_effects = summary.loc[f"{covariate}_node", "Final Parameter"]
    leaf_effects = fitted.varm[_effect_key(covariate)]["Effect"]
    return pd.DataFrame.from_records(
        (
            (
                node.name,
                node.up.name if node.up is not None else None,
                node.dist,
                node.is_leaf,
                node_effects.get(node.name, 0.0) if node.up is not None else 0.0,
                leaf_effects.get(node.name, np.nan) if node.is_leaf else np.nan,
            )
            for node in tree.traverse("postorder")
        ),
        columns=["Node", "Parent", "Distance", "Leaf", "Node effect", "Cell effect"],
    ).set_index("Node")


def plot_tasccoda_tree(
    fitted: AnnData,
    *,
    tree: str | Tree | None = None,
    tight_text: bool = False,
    show_scale: bool = False,
    units: Literal["px", "mm", "in"] = "px",
    figsize: tuple[float | None, float | None] = (None, None),
    dpi: int = 100,
    save: str | Path | None = None,
) -> tuple[Tree, TreeStyle]:
    """Return an ETE tree with node labels, optionally rendered to a file."""
    from ete4.treeview import TextFace, TreeStyle, faces

    phylogeny = _figure_tree(fitted, tree)

    def layout(node):
        label = TextFace(node.name, tight_text=tight_text)
        faces.add_face_to_node(label, node, column=0, position="branch-right")

    style = TreeStyle()
    style.show_leaf_name = False
    style.layout_fn = layout
    style.show_scale = show_scale
    if save is not None:
        phylogeny.render(
            str(save),
            tree_style=style,
            units=units,
            w=figsize[0],
            h=figsize[1],
            dpi=dpi,
        )
    return phylogeny, style


def plot_tasccoda_tree_effects(
    fitted: AnnData,
    *,
    covariate: str,
    tree: str | Tree | None = None,
    show_legend: bool | None = None,
    show_leaf_effects: bool = False,
    tight_text: bool = False,
    show_scale: bool = False,
    units: Literal["px", "mm", "in"] = "px",
    figsize: tuple[float | None, float | None] = (None, None),
    dpi: int = 100,
    save: str | Path | None = None,
) -> tuple[Tree, TreeStyle] | Figure:
    """Scale node circles by fitted effects and optionally align a leaf effect chart."""
    from ete4.treeview import CircleFace, NodeStyle, TextFace, TreeStyle, faces

    tree = _figure_tree(fitted, tree)
    _collapse_lineage(tree)
    source = _tree_effect_data(fitted, covariate, tree)
    max_effect = source["Node effect"].abs().max()
    effects = source[["Node effect", "Cell effect"]].to_numpy()
    for node, (node_effect, cell_effect) in zip(
        tree.traverse("postorder"), effects, strict=True
    ):
        node_style = NodeStyle()
        node_style["size"] = 0
        node.set_style(node_style)
        node.add_prop("node_effect", node_effect)
        node.add_prop("leaf_effect", cell_effect if node.is_leaf else 0.0)

    def layout(node):
        label = TextFace(node.name, tight_text=tight_text)
        label.margin_left = 10
        faces.add_face_to_node(label, node, column=0, position="aligned")
        effect = node.props["node_effect"]
        if effect != 0:
            color = "blue" if effect > 0 else "red"
            face = CircleFace(radius=10 * abs(effect) / max_effect, color=color)
            faces.add_face_to_node(face, node, column=0)

    style = TreeStyle()
    style.show_leaf_name = False
    style.layout_fn = layout
    style.show_scale = show_scale
    style.draw_guiding_lines = True
    style.legend_position = 1
    include_legend = not show_leaf_effects if show_legend is None else show_legend
    if include_legend and max_effect > 0:
        style.legend.add_face(TextFace("Effects"), column=0)
        style.legend.add_face(TextFace("       "), column=1)
        for step in (4, 3, 2, 1):
            radius = 2.5 * step
            effect = max_effect * step / 4
            style.legend.add_face(CircleFace(radius, "red"), column=0)
            style.legend.add_face(TextFace(f"{-effect:.2f} "), column=0)
            style.legend.add_face(CircleFace(radius, "blue"), column=1)
            style.legend.add_face(TextFace(f" {effect:.2f}"), column=1)

    if show_leaf_effects:
        return _plot_leaf_effects(tree, style, source, figsize, units, dpi, save)
    if save is not None:
        tree.render(
            str(save),
            tree_style=style,
            units=units,
            w=figsize[0],
            h=figsize[1],
            dpi=dpi,
        )
    return tree, style


def _plot_leaf_effects(tree, style, source, figsize, units, dpi, save):
    from tempfile import TemporaryDirectory

    import seaborn as sns
    from matplotlib import pyplot as plt

    with TemporaryDirectory() as folder:
        image_path = Path(folder) / "tree.png"
        tree.render(str(image_path), tree_style=style, units="in")
        image = plt.imread(image_path)

    leaves = source.loc[source["Leaf"]].reset_index()
    palette = {
        name: "blue" if value > 0 else "red"
        for name, value in leaves[["Node", "Cell effect"]].itertuples(index=False)
    }
    divisor = {"px": dpi, "mm": 25.4, "in": 1}[units]
    size = [10 if length is None else length / divisor for length in figsize]
    fig, (lineage, bars) = plt.subplots(1, 2, figsize=size, dpi=dpi)
    sns.barplot(
        data=leaves,
        x="Cell effect",
        y="Node",
        hue="Node",
        order=leaves["Node"].tolist(),
        palette=palette,
        legend=False,
        ax=bars,
    )
    lineage.imshow(image)
    lineage.set_axis_off()
    bars.yaxis.set_visible(False)
    bars.spines[["left", "right", "top"]].set_visible(False)
    limit = leaves["Cell effect"].abs().max()
    if limit > 0:
        bars.set_xlim(-limit, limit)
    bars.set_xlabel("Effect")
    fig.subplots_adjust(wspace=0)
    if save is not None:
        fig.savefig(save)
    return fig


def composition_effect_umap_data(
    cells: AnnData,
    fitted: AnnData,
    *,
    cluster_key: str,
    covariates: str | Sequence[str],
    plot_credible: bool = False,
) -> pd.DataFrame:
    """Broadcast saved cell-type effect values to the original cell axis."""
    _check_composition_axes(fitted)
    names = [covariates] if isinstance(covariates, str) else list(covariates)
    if not names or len(names) != len(set(names)):
        raise ValueError("Provide distinct covariates to plot")
    labels = cells.obs[cluster_key].astype("string")
    unknown = labels[labels.notna() & ~labels.isin(fitted.var_names)].unique().tolist()
    if unknown:
        raise ValueError(f"No fitted abundance effect for cell types {unknown}")
    source = {}
    for name in names:
        effects = fitted.varm[_effect_key(name)]
        column = "Effect" if "Effect" in effects else "Final Parameter"
        values = labels.map(effects[column]).astype(float)
        source[name] = values.mask(values.eq(0)) if plot_credible else values
    return pd.DataFrame(source, index=cells.obs_names)


def plot_composition_effect_umap(
    cells: AnnData,
    fitted: AnnData,
    *,
    cluster_key: str,
    covariates: str | Sequence[str],
    plot_credible: bool = False,
    color_map=None,
    ax=None,
    save: str | Path | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
    show: bool = False,
    **kwargs,
) -> Figure:
    """Color the stored UMAP by one or more fitted cell-type effects."""
    import scanpy as sc
    from anndata import AnnData

    effects = composition_effect_umap_data(
        cells,
        fitted,
        cluster_key=cluster_key,
        covariates=covariates,
        plot_credible=plot_credible,
    )
    colors = effects.add_prefix("effect_df_")
    obs = cells.obs.assign(**colors)
    data = AnnData(
        obs=obs, obsm=dict(cells.obsm), obsp=dict(cells.obsp), uns=dict(cells.uns)
    )
    if kwargs.get("use_raw") and cells.raw is not None:
        data.raw = cells.raw.to_adata()
    values = effects.to_numpy()
    finite = values[np.isfinite(values)]
    if finite.size:
        vmin = float(finite.min()) if vmin is None else vmin
        vmax = float(finite.max()) if vmax is None else vmax
    if color_map is not None and "cmap" in kwargs:
        raise ValueError("Use color_map or cmap once")
    cmap = kwargs.pop("cmap", color_map)
    figure = sc.pl.legacy.umap(
        data,
        color=colors.columns.tolist(),
        cmap=cmap,
        ax=ax,
        vmin=vmin,
        vmax=vmax,
        show=False,
        return_fig=ax is None,
        **kwargs,
    )
    if ax is not None:
        figure = ax.get_figure(root=True)
    if save is not None:
        figure.savefig(save)
    if show:
        figure.show()
    return figure
