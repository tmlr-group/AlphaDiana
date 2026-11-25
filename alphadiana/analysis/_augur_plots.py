"""Plots for fitted Augur scores and feature importances.

Adapted from pertpy 9829c1a2 under the MIT license.
See third_party/pertpy-LICENSE.txt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import matplotlib.pyplot as plt
import pandas as pd
from anndata import AnnData

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure


def plot_dp_scatter(  # pragma: no cover
    results: pd.DataFrame,
    *,
    top_n: int | None = None,
    ax: Axes | None = None,
    return_fig: bool = False,
) -> Figure | None:
    """Plot scatterplot of differential prioritization.

    Args:
        results: Results after running differential prioritization.
        top_n: optionally, the number of top prioritized cell types to label in the plot
        ax: optionally, axes used to draw plot
        return_fig: Return the figure when requested.

    Returns:
        If `return_fig` is `True`, returns the figure, otherwise `None`.

    Examples:
        >>> from alphadiana.analysis.augur import Augur
        >>> from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset
        >>> adata = load_pertpy_dataset("bhattacherjee")
        >>> ag_rfc = Augur("random_forest_classifier")

        >>> data_15 = ag_rfc.load(adata, condition_label="Maintenance_Cocaine", treatment_label="withdraw_15d_Cocaine")
        >>> adata_15, results_15 = ag_rfc.predict(data_15, random_state=None, n_threads=4)
        >>> adata_15_permute, results_15_permute = ag_rfc.predict(data_15, augur_mode="permute", n_subsamples=100, random_state=None, n_threads=4)

        >>> data_48 = ag_rfc.load(adata, condition_label="Maintenance_Cocaine", treatment_label="withdraw_48h_Cocaine")
        >>> adata_48, results_48 = ag_rfc.predict(data_48, random_state=None, n_threads=4)
        >>> adata_48_permute, results_48_permute = ag_rfc.predict(data_48, augur_mode="permute", n_subsamples=100, random_state=None, n_threads=4)

        >>> pvals = ag_rfc.predict_differential_prioritization(augur_results1=results_15, augur_results2=results_48, \
            permuted_results1=results_15_permute, permuted_results2=results_48_permute)
        >>> ag_rfc.plot_dp_scatter(pvals)

    Preview:
        .. image:: /_static/docstring_previews/augur_dp_scatter.png
    """
    x = results["mean_augur_score1"]
    y = results["mean_augur_score2"]

    if ax is None:
        _, ax = plt.subplots()
    scatter = ax.scatter(x, y, c=results.z, cmap="Greens")

    # adding optional labels
    top_n_index = results.sort_values(by="pval").index[:top_n]
    for idx in top_n_index:
        ax.annotate(
            results.loc[idx, "cell_type"],
            (
                results.loc[idx, "mean_augur_score1"],
                results.loc[idx, "mean_augur_score2"],
            ),
        )

    # add diagonal
    limits = max(ax.get_xlim(), ax.get_ylim())
    (_,) = ax.plot(limits, limits, ls="--", c=".3")

    # formatting and details
    plt.xlabel("Augur scores 1")
    plt.ylabel("Augur scores 2")
    legend1 = ax.legend(
        *scatter.legend_elements(),
        loc="center left",
        title="z-scores",
        bbox_to_anchor=(1, 0.5),
    )
    ax.add_artist(legend1)

    if return_fig:
        return plt.gcf()
    plt.show()
    return None


def plot_important_features(  # pragma: no cover
    data: dict[str, Any],
    *,
    key: str = "augurpy_results",
    top_n: int = 10,
    ax: Axes | None = None,
    return_fig: bool = False,
) -> Figure | None:
    """Plot a lollipop plot of the n features with largest feature importances.

    Args:
        data: results after running `predict()` as dictionary or the AnnData object.
        key: Key in the AnnData object of the results
        top_n: n number feature importance values to plot. Default is 10.
        ax: optionally, axes used to draw plot
        return_fig: Return the figure when requested.

    Returns:
        If `return_fig` is `True`, returns the figure, otherwise `None`.

    Examples:
        >>> from alphadiana.analysis.augur import Augur
        >>> from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset
        >>> adata = load_pertpy_dataset("sc_sim_augur")
        >>> ag_rfc = Augur("random_forest_classifier")
        >>> loaded_data = ag_rfc.load(adata)
        >>> v_adata, v_results = ag_rfc.predict(
        ...     loaded_data, subsample_size=20, select_variance_features=True, n_threads=4
        ... )
        >>> ag_rfc.plot_important_features(v_results)

    Preview:
        .. image:: /_static/docstring_previews/augur_important_features.png
    """
    results = data.uns[key] if isinstance(data, AnnData) else data
    n_features = (
        results["feature_importances"]
        .groupby("genes", as_index=False)
        .feature_importances.mean()
        .sort_values(by="feature_importances")[-top_n:]
    )

    if ax is None:
        _, ax = plt.subplots()
    y_axes_range = range(1, top_n + 1)
    ax.hlines(
        y_axes_range,
        xmin=0,
        xmax=n_features["feature_importances"],
    )

    ax.plot(n_features["feature_importances"], y_axes_range, "o")

    plt.xlabel("Mean Feature Importance")
    plt.ylabel("Gene")
    plt.yticks(y_axes_range, n_features["genes"])

    if return_fig:
        return plt.gcf()
    plt.show()
    return None


def plot_lollipop(  # pragma: no cover
    data: dict[str, Any] | AnnData,
    *,
    key: str = "augurpy_results",
    ax: Axes | None = None,
    return_fig: bool = False,
) -> Figure | None:
    """Plot a lollipop plot of the mean augur values.

    Args:
        data: results after running `predict()` as dictionary or the AnnData object.
        key: .uns key in the results AnnData object.
        ax: optionally, axes used to draw plot.
        return_fig: Return the figure when requested.

    Returns:
        If `return_fig` is `True`, returns the figure, otherwise `None`.

    Examples:
        >>> from alphadiana.analysis.augur import Augur
        >>> from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset
        >>> adata = load_pertpy_dataset("sc_sim_augur")
        >>> ag_rfc = Augur("random_forest_classifier")
        >>> loaded_data = ag_rfc.load(adata)
        >>> v_adata, v_results = ag_rfc.predict(
        ...     loaded_data, subsample_size=20, select_variance_features=True, n_threads=4
        ... )
        >>> ag_rfc.plot_lollipop(v_results)

    Preview:
        .. image:: /_static/docstring_previews/augur_lollipop.png
    """
    results = data.uns[key] if isinstance(data, AnnData) else data
    if ax is None:
        _, ax = plt.subplots()
    y_axes_range = range(1, len(results["summary_metrics"].columns) + 1)
    ax.hlines(
        y_axes_range,
        xmin=0,
        xmax=results["summary_metrics"]
        .sort_values("mean_augur_score", axis=1)
        .loc["mean_augur_score"],
    )

    ax.plot(
        results["summary_metrics"]
        .sort_values("mean_augur_score", axis=1)
        .loc["mean_augur_score"],
        y_axes_range,
        "o",
    )

    plt.xlabel("Mean Augur Score")
    plt.ylabel("Cell Type")
    plt.yticks(
        y_axes_range,
        results["summary_metrics"].sort_values("mean_augur_score", axis=1).columns,
    )

    if return_fig:
        return plt.gcf()
    plt.show()
    return None


def plot_scatterplot(  # pragma: no cover
    results1: dict[str, Any],
    results2: dict[str, Any],
    *,
    top_n: int | None = None,
    return_fig: bool = False,
) -> Figure | None:
    """Create scatterplot with two augur results.

    Args:
        results1: results after running `predict()`
        results2: results after running `predict()`
        top_n: optionally, the number of top prioritized cell types to label in the plot
        return_fig: Return the figure when requested.

    Returns:
        Axes of the plot.

    Examples:
        >>> from alphadiana.analysis.augur import Augur
        >>> from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset
        >>> adata = load_pertpy_dataset("sc_sim_augur")
        >>> ag_rfc = Augur("random_forest_classifier")
        >>> loaded_data = ag_rfc.load(adata)
        >>> h_adata, h_results = ag_rfc.predict(loaded_data, subsample_size=20, n_threads=4)
        >>> v_adata, v_results = ag_rfc.predict(
        ...     loaded_data, subsample_size=20, select_variance_features=True, n_threads=4
        ... )
        >>> ag_rfc.plot_scatterplot(v_results, h_results)

    Preview:
        .. image:: /_static/docstring_previews/augur_scatterplot.png
    """
    cell_types = results1["summary_metrics"].columns

    _, ax = plt.subplots()
    ax.scatter(
        results1["summary_metrics"].loc["mean_augur_score", cell_types],
        results2["summary_metrics"].loc["mean_augur_score", cell_types],
    )

    # adding optional labels
    top_n_cell_types = (
        (
            results1["summary_metrics"].loc["mean_augur_score"]
            - results2["summary_metrics"].loc["mean_augur_score"]
        )
        .sort_values(ascending=False)
        .index[:top_n]
    )
    for txt in top_n_cell_types:
        ax.annotate(
            txt,
            (
                results1["summary_metrics"].loc["mean_augur_score", txt],
                results2["summary_metrics"].loc["mean_augur_score", txt],
            ),
        )

    # adding diagonal
    limits = max(ax.get_xlim(), ax.get_ylim())
    ax.plot(limits, limits, ls="--", c=".3")

    plt.xlabel("Augur scores 1")
    plt.ylabel("Augur scores 2")

    if return_fig:
        return plt.gcf()
    plt.show()
    return None
