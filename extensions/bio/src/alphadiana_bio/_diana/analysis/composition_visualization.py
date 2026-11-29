"""Observed composition and posterior effect figure sources for scCODA and tascCODA."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.sparse import issparse

from alphadiana.analysis.cell_type_composition import (
    _check_composition_axes,
    _effect_key,
)

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.axes import Axes
    from matplotlib.colors import Colormap
    from matplotlib.figure import Figure

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _counts(data: AnnData) -> np.ndarray:
    values = data.X
    if values is None:
        raise ValueError("Provide sample-level cell type counts in X")
    return values.toarray() if issparse(values) else np.asarray(values)


def composition_stack_data(
    data: AnnData, *, feature: str = "samples", level_order: Sequence[str] | None = None
) -> pd.DataFrame:
    """Return percent composition of each sample or sum of counts per covariate."""
    counts = _counts(data)
    if feature == "samples":
        levels = data.obs_names
        source = pd.DataFrame(counts, index=levels, columns=data.var_names)
        if level_order is not None:
            if len(level_order) != len(levels) or set(level_order) != set(levels):
                raise ValueError("level_order must contain each sample once")
            source = source.loc[list(level_order)]
    else:
        labels = data.obs[feature]
        if level_order is None:
            levels = (
                labels.cat.categories
                if isinstance(labels.dtype, pd.CategoricalDtype)
                else labels.dropna().unique()
            )
        else:
            if len(level_order) != labels.nunique() or set(level_order) != set(
                labels.dropna()
            ):
                raise ValueError(
                    "level_order must contain each observed covariate level once"
                )
            levels = level_order
        source = pd.DataFrame(
            [
                counts[labels.eq(level).fillna(False).to_numpy(dtype=bool)].sum(axis=0)
                for level in levels
            ],
            index=levels,
            columns=data.var_names,
            dtype=float,
        )
    return source.div(source.sum(axis=1, skipna=False), axis=0) * 100


def plot_composition_stack(
    data: AnnData,
    *,
    feature: str = "samples",
    level_order: Sequence[str] | None = None,
    palette: str | Colormap = "tab20",
    show_legend: bool = True,
    figsize: tuple[float, float] | None = None,
    dpi: int = 100,
) -> Figure:
    """Draw percentage stacks with one bar per sample or group."""
    from matplotlib import colormaps
    from matplotlib import pyplot as plt

    source = composition_stack_data(data, feature=feature, level_order=level_order)
    colors = colormaps.get_cmap(palette)
    figure, ax = plt.subplots(figsize=figsize, dpi=dpi)
    positions = np.arange(len(source))
    baseline = np.zeros(len(source))
    for i, name in enumerate(source):
        amounts = source[name].to_numpy()
        ax.bar(
            positions,
            amounts,
            bottom=baseline,
            color=colors(i % colors.N),
            width=0.85,
            label=name,
            linewidth=0,
        )
        baseline += amounts
    ax.set(title=feature, ylabel="Proportion")
    ax.set_xticks(positions, source.index, rotation=45, ha="right")
    if show_legend:
        ax.legend(loc="upper left", bbox_to_anchor=(1, 1))
    return figure


def composition_boxplot_data(
    data: AnnData,
    *,
    feature: str,
    y_scale: Literal["relative", "count", "log", "log10"] = "relative",
    cell_types: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Return cell-type abundances by sample on the requested scale."""
    counts = _counts(data)
    if y_scale == "relative":
        with np.errstate(divide="ignore", invalid="ignore"):
            counts = counts / counts.sum(axis=1, keepdims=True)
        value_name = "Proportion"
    elif y_scale in ("log", "log10"):
        positive = np.where(counts == 0, 0.5, counts)
        counts = np.log(positive) if y_scale == "log" else np.log10(positive)
        value_name = f"{y_scale}(count)"
    elif y_scale == "count":
        value_name = "count"
    else:
        raise ValueError(f"Unknown composition scale: {y_scale!r}")
    if feature in ("Cell type", value_name):
        raise ValueError(f"Covariate name {feature!r} is reserved in the figure source")
    sample_positions = np.tile(np.arange(data.n_obs), data.n_vars)
    source = pd.DataFrame(
        {
            feature: data.obs[feature].iloc[sample_positions].reset_index(drop=True),
            "Cell type": data.var_names.repeat(data.n_obs),
            value_name: counts.T.ravel(),
        }
    )
    if cell_types is not None:
        source = source.loc[source["Cell type"].isin(cell_types)]
    return source


def plot_composition_boxplots(
    data: AnnData,
    *,
    feature: str,
    y_scale: Literal["relative", "count", "log", "log10"] = "relative",
    cell_types: Sequence[str] | None = None,
    level_order: Sequence[str] | None = None,
    plot_facets: bool = False,
    layout: Literal["long", "wide"] = "long",
    add_dots: bool = False,
    show_legend: bool = True,
    palette: str | Colormap | Sequence[str] = "Blues",
    args_boxplot: dict | None = None,
    args_swarmplot: dict | None = None,
    figsize: tuple[float, float] | None = None,
    dpi: int = 100,
) -> Figure:
    """Draw grouped boxes or one panel per cell type."""
    import seaborn as sns
    from matplotlib import pyplot as plt
    from matplotlib.colors import Colormap

    source = composition_boxplot_data(
        data, feature=feature, y_scale=y_scale, cell_types=cell_types
    )
    if source.empty:
        raise ValueError("The requested cell types are absent from the composition")
    value = source.columns[-1]
    boxes = dict(args_boxplot or {})
    dots = dict(args_swarmplot or {})
    colors = (
        list(palette(np.arange(source[feature].nunique())))
        if isinstance(palette, Colormap)
        else palette
    )
    if plot_facets:
        if layout not in ("long", "wide"):
            raise ValueError("layout must be long or wide")
        size = np.sqrt(data.n_vars)
        wrap = int(np.ceil(size) if layout == "wide" else np.floor(size))
        height, width = figsize or (3, 6)
        order = (
            list(source[feature].dropna().unique())
            if level_order is None
            else level_order
        )
        panel = sns.FacetGrid(
            source,
            col="Cell type",
            sharey=False,
            col_wrap=wrap,
            height=height,
            aspect=np.round(width / height, 2),
        )
        boxes.setdefault("legend", show_legend)
        panel.map_dataframe(
            sns.boxplot, x=feature, y=value, palette=colors, order=order, **boxes
        )
        if add_dots:
            if "hue" not in dots:
                dots.setdefault("color", "black")
            dots.setdefault("legend", False)
            panel.map_dataframe(sns.swarmplot, x=feature, y=value, order=order, **dots)
            panel.set_titles("{col_name}")
        panel.figure.set_dpi(dpi)
        return panel.figure

    figure, ax = plt.subplots(figsize=figsize, dpi=dpi)
    if level_order is not None:
        boxes.setdefault("hue_order", level_order)
        dots.setdefault("hue_order", level_order)
    boxes.setdefault("fliersize", 1)
    sns.boxplot(
        data=source,
        x="Cell type",
        y=value,
        hue=feature,
        palette=colors,
        ax=ax,
        **boxes,
    )
    if add_dots:
        dots.setdefault("dodge", True)
        dots.setdefault("palette", "dark:black")
        sns.swarmplot(data=source, x="Cell type", y=value, hue=feature, ax=ax, **dots)
    ax.tick_params(axis="x", labelrotation=90)
    if show_legend:
        handles, names = ax.get_legend_handles_labels()
        first = {name: handles[names.index(name)] for name in names}
        ax.legend(
            first.values(),
            first.keys(),
            loc="upper left",
            bbox_to_anchor=(1, 1),
            title=feature,
        )
    elif ax.legend_ is not None:
        ax.legend_.remove()
    return figure


def composition_dispersion_data(
    data: AnnData, *, abundant_threshold: float = 0.9
) -> pd.DataFrame:
    """Return presence and dispersion of each observed cell type."""
    if not 0 <= abundant_threshold <= 1:
        raise ValueError("abundant_threshold must be between zero and one")
    counts = _counts(data)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = counts / counts.sum(axis=1, keepdims=True)
        dispersion = relative.var(axis=0) / relative.mean(axis=0)
    absent = (counts == 0).sum(axis=0) / data.n_obs
    return pd.DataFrame(
        {
            "Total dispersion": dispersion,
            "Cell type": data.var_names,
            "Presence": 1 - absent,
            "Is abundant": absent < 1 - abundant_threshold,
        }
    )


def plot_composition_dispersion(
    data: AnnData,
    *,
    abundant_threshold: float = 0.9,
    default_color: str = "Grey",
    abundant_color: str = "Red",
    label_cell_types: bool = True,
    figsize: tuple[float, float] | None = None,
    dpi: int = 100,
    ax: Axes | None = None,
) -> Figure:
    """Draw prevalence and dispersion for choosing a reference cell type."""
    import seaborn as sns
    from matplotlib import pyplot as plt

    source = composition_dispersion_data(data, abundant_threshold=abundant_threshold)
    if ax is None:
        _, ax = plt.subplots(figsize=figsize, dpi=dpi)
    sns.scatterplot(
        data=source,
        x="Presence",
        y="Total dispersion",
        hue="Is abundant",
        palette={False: default_color, True: abundant_color},
        ax=ax,
    )
    if label_cell_types:
        from adjustText import adjust_text

        abundant = source.loc[source["Is abundant"]]
        texts = [
            ax.text(x, y, name)
            for x, y, name in abundant[
                ["Presence", "Total dispersion", "Cell type"]
            ].itertuples(index=False, name=None)
            if np.isfinite(y)
        ]
        if texts:
            adjust_text(texts, ax=ax)
    ax.legend(loc="upper left", bbox_to_anchor=(1, 1), title="Is abundant")
    from matplotlib.figure import SubFigure

    figure = ax.get_figure()
    return figure.figure if isinstance(figure, SubFigure) else figure


def composition_effect_plot_data(
    fitted: AnnData,
    *,
    parameter: str = "log2-fold change",
    covariates: str | Sequence[str] | None = None,
    plot_zero_covariate: bool = True,
    plot_zero_cell_type: bool = False,
    plot_facets: bool = False,
) -> pd.DataFrame:
    """Return cell-level effect values from the saved composition summaries."""
    params = fitted.uns["scCODA_params"]
    _check_composition_axes(fitted)
    if "samples" not in params["mcmc"]:
        raise ValueError("Fit a composition model before plotting effects")
    requested = [covariates] if isinstance(covariates, str) else covariates
    effects = {}
    for name in params["covariate_names"]:
        if requested is not None and not any(term in name for term in requested):
            continue
        series = fitted.varm[_effect_key(name)][parameter]
        if plot_zero_covariate or series.any():
            effects[name] = series
    if not effects:
        raise ValueError("No covariate effects match the requested selection")
    frame = pd.DataFrame(effects)
    frame.index = frame.index.rename("Cell Type")
    source = frame.reset_index().melt(id_vars="Cell Type", var_name="Covariate")
    if not plot_zero_cell_type:
        zero_covariates = set(effects) - {
            name for name in effects if effects[name].any()
        }
        if plot_facets and zero_covariates and len(effects) > len(zero_covariates):
            # Preserve the pinned set iteration and sort before removing zero types.
            sentinel = pd.DataFrame(
                [
                    {"Covariate": name, "Cell Type": "zero", "value": 0}
                    for name in zero_covariates
                ]
            )
            real_rows = len(source)
            source = pd.concat([source, sentinel], ignore_index=True)
            order = pd.Categorical(source["Covariate"], list(effects))
            source = (
                source.assign(_order=order).sort_values("_order").drop(columns="_order")
            )
            source = source.loc[source.index < real_rows]
        nonzero_types = frame.index[frame.ne(0).any(axis=1)]
        source = source.loc[source["Cell Type"].isin(nonzero_types)]
    return source.reset_index(drop=True)


def plot_composition_effects(
    fitted: AnnData,
    *,
    parameter: str = "log2-fold change",
    covariates: str | Sequence[str] | None = None,
    plot_facets: bool = True,
    plot_zero_covariate: bool = True,
    plot_zero_cell_type: bool = False,
    level_order: Sequence[str] | None = None,
    palette: str | Colormap = "tab20",
    args_barplot: dict | None = None,
    figsize: tuple[float, float] | None = None,
    dpi: int = 100,
) -> Figure:
    """Draw saved effects with one panel per covariate or one grouped chart."""
    import seaborn as sns
    from matplotlib import pyplot as plt
    from matplotlib.colors import Colormap

    source = composition_effect_plot_data(
        fitted,
        parameter=parameter,
        covariates=covariates,
        plot_zero_covariate=plot_zero_covariate,
        plot_zero_cell_type=plot_zero_cell_type,
        plot_facets=plot_facets,
    )
    if source.empty:
        raise ValueError(
            "No effects to draw; include zero-valued cell types to display them"
        )
    options = dict(args_barplot or {})
    names = source["Covariate"].unique()
    hue = "Cell Type" if plot_facets or len(names) == 1 else "Covariate"
    colors = (
        [palette(i % palette.N) for i in range(source[hue].nunique())]
        if isinstance(palette, Colormap)
        else palette
    )
    if plot_facets:
        height, width = figsize or (3, 6)
        panel = sns.FacetGrid(
            source,
            col="Covariate",
            sharey=True,
            sharex=False,
            height=height,
            aspect=np.round(width / height, 2),
        )
        panel.map_dataframe(
            sns.barplot,
            x="Cell Type",
            y="value",
            hue="Cell Type",
            palette=colors,
            order=level_order,
            hue_order=level_order,
            **options,
        )
        panel.set_xticklabels(rotation=90)
        panel.set(ylabel=parameter)
        for ax, name in zip(panel.axes.flat, panel.col_names, strict=True):
            ax.set_title(name)
            n_labels = len(ax.get_xticklabels())
            if 0 < n_labels < 5:
                ax.set_aspect(10 / n_labels)
        panel.figure.set_dpi(dpi)
        return panel.figure
    figure, ax = plt.subplots(figsize=figsize, dpi=dpi)
    sns.barplot(
        data=source,
        x="Cell Type",
        y="value",
        hue=hue,
        palette=colors,
        order=level_order,
        ax=ax,
        **options,
    )
    if len(names) == 1:
        ax.set_title(names[0])
    ax.tick_params(axis="x", labelrotation=90)
    return figure
