"""Evaluate saved expression predictions by cell type and against observed profiles."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy.stats import linregress

from alphadiana.analysis.group_distances import GroupDistance

if TYPE_CHECKING:
    from collections.abc import Sequence

    from anndata import AnnData
    from matplotlib.figure import Figure

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def evaluate_expression_predictions(
    cells: AnnData,
    *,
    cell_type_key: str,
    condition_key: str,
    control: str,
    perturbed: str,
    predictions: Sequence[str],
) -> pd.DataFrame:
    """Score saved predictions for each observed cell type in first-seen order.

    Control, perturbation and prediction cells use the same ordered features
    in `cells.X`. Prediction conditions are evaluated in the supplied order.
    """
    if control == perturbed:
        raise ValueError("Control and perturbed conditions must be distinct")
    scaled = GroupDistance("edistance")
    mean_variance = GroupDistance("mean_var_distribution")
    rows = []
    for cell_type in cells.obs[cell_type_key].unique():
        cohort = cells[cells.obs[cell_type_key] == cell_type]
        labels = cohort.obs[condition_key]
        control_cells = cohort[labels == control].X
        measured = cohort[labels == perturbed].X
        for prediction in predictions:
            predicted = cohort[labels == prediction].X
            rows.append(
                {
                    "cell_type": cell_type,
                    "predicted": prediction,
                    "scaled_energy_distance": scaled.compare_distance(
                        measured, predicted, control_cells, mode="scaled"
                    ),
                    "mean_variance_distance": mean_variance(measured, predicted),
                }
            )
    return pd.DataFrame.from_records(
        rows, columns=["cell_type", "predicted", "scaled_energy_distance", "mean_variance_distance"]
    )


def expression_regression(
    cells: AnnData,
    *,
    condition_key: str,
    predicted: str,
    observed: str,
    statistic: Literal["mean", "variance"] = "mean",
    selected_genes: Sequence[str] | None = None,
    comparison: str | None = None,
) -> tuple[pd.DataFrame, pd.Series]:
    """Return per-gene regression plot inputs and the squared correlations.

    The AnnData must contain saved predicted and observed cells with the same
    ordered genes. Use `selected_genes` for the second, gene-restricted score.
    For variance, `comparison` adds an overlay and leaves the scores based
    on the predicted and observed conditions.
    """
    if predicted == observed:
        raise ValueError("Predicted and observed conditions must be distinct")
    predicted_cells = cells[cells.obs[condition_key].eq(predicted)]
    observed_cells = cells[cells.obs[condition_key].eq(observed)]
    if not predicted_cells.n_obs or not observed_cells.n_obs:
        raise ValueError("Predicted and observed conditions must both contain cells")

    if statistic == "mean":
        def summarize(values):
            return np.asarray(np.mean(values, axis=0)).ravel()
    elif statistic == "variance":
        from fast_array_utils.stats import mean_var

        def summarize(values):
            return np.asarray(mean_var(values, axis=0)[1])
    else:
        raise ValueError(f"Unknown expression statistic {statistic!r}")

    x = summarize(predicted_cells.X)
    y = summarize(observed_cells.X)
    table = pd.DataFrame({predicted: x, observed: y}, index=cells.var_names)
    table.attrs["statistic"] = statistic
    if comparison is not None:
        if statistic != "variance" or comparison in (predicted, observed):
            raise ValueError("A variance overlay requires a third distinct condition")
        comparison_cells = cells[cells.obs[condition_key].eq(comparison)]
        if not comparison_cells.n_obs:
            raise ValueError("The variance overlay condition must contain cells")
        table[comparison] = summarize(comparison_cells.X)
    scores = {"all_genes": linregress(x, y).rvalue**2}
    if selected_genes is not None:
        genes = list(selected_genes)
        x = summarize(predicted_cells[:, genes].X)
        y = summarize(observed_cells[:, genes].X)
        scores["selected_genes"] = linregress(x, y).rvalue**2
    return table, pd.Series(scores, name="r_squared")


def plot_expression_prediction_scores(
    scores: pd.DataFrame, *, metric: Literal["scaled_energy_distance", "mean_variance_distance"]
) -> Figure:
    """Plot a selected score by saved prediction condition and cell type."""
    import seaborn as sns
    from matplotlib import pyplot as plt

    figure, ax = plt.subplots(figsize=(2, 1))
    sns.swarmplot(data=scores, x=metric, y="predicted", hue="cell_type", ax=ax)
    ax.legend(bbox_to_anchor=(1, 1.1), title="cell_type")
    return figure


def plot_expression_regression(
    table: pd.DataFrame,
    scores: pd.Series,
    *,
    labels: tuple[str, str] = ("predicted", "ground truth"),
    highlighted_genes: Sequence[str] = (),
    score_position: tuple[float, float] = (0.3, 0.8),
) -> Figure:
    """Plot the profiles and squared correlations from `expression_regression`."""
    import seaborn as sns
    from matplotlib import pyplot as plt

    x, y, *extra = table.columns
    comparison = extra[0] if extra else None
    highlights = table.loc[list(highlighted_genes)]
    adjust_labels = table.attrs.get("statistic") == "mean" and not highlights.empty
    if adjust_labels:
        from adjustText import adjust_text

    with sns.axes_style("darkgrid"), sns.plotting_context("notebook"):
        figure, ax = plt.subplots()
        sns.regplot(data=table, x=x, y=y, ax=ax)
    ax.set_xlabel(labels[0], fontsize=14)
    ax.set_ylabel(labels[1], fontsize=14)
    ax.tick_params(labelsize=14)
    if comparison is not None:
        ax.scatter(table[x], table[comparison], marker="*", c="grey", alpha=0.5, label=f"{x}-{comparison}")
        ax.legend(loc="center left", bbox_to_anchor=(1, 0.5))
    if not highlights.empty:
        texts = []
        for gene, values in highlights.iterrows():
            x_value, y_value = values[x], values[y]
            texts.append(ax.text(x_value, y_value, gene, fontsize=11, color="black"))
            ax.plot(x_value, y_value, "o", color="red", markersize=5)
            if comparison is not None:
                ax.text(x_value, values[comparison], "*", color="black", alpha=0.5)
        if adjust_labels:
            adjust_text(
                texts,
                x=table[x].to_numpy(),
                y=table[y].to_numpy(),
                ax=ax,
                arrowprops={"arrowstyle": "->", "color": "grey", "lw": 0.5},
                force_static=(0.0, 0.0),
            )
    x_position, y_position = score_position
    x_max, y_max = table[[x, y]].max()
    ax.text(
        x_max - x_max * x_position,
        y_max - y_position * y_max,
        r"$\mathrm{R^2_{\mathrm{\mathsf{all\ genes}}}}$= " + f"{scores['all_genes']:.2f}",
        fontsize=14,
    )
    if "selected_genes" in scores.index:
        ax.text(
            x_max - x_max * x_position,
            y_max - (y_position + 0.15) * y_max,
            r"$\mathrm{R^2_{\mathrm{\mathsf{selected\ genes}}}}$= " + f"{scores['selected_genes']:.2f}",
            fontsize=14,
        )
    return figure
