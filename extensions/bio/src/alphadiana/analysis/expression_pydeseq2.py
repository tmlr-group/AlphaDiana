"""PyDESeq2 fits and Wald contrasts on sample-level count data."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from anndata import AnnData
from scipy.sparse import issparse

from alphadiana.analysis._expression_design import ExpressionDesign, selected_counts

if TYPE_CHECKING:
    from matplotlib.figure import Figure
    from pydeseq2.dds import DeseqDataSet


@dataclass(frozen=True)
class PyDeseq2ExpressionFit:
    """Fitted count model reused across one or more Wald contrasts."""

    dds: "DeseqDataSet" = field(repr=False)
    _design: ExpressionDesign = field(repr=False)

    @property
    def design(self) -> pd.DataFrame:
        return self._design.frame.copy()

    def cond(self, **conditions) -> pd.Series:
        """Build a design vector for the supplied condition values."""
        return self._design.require_formula().cond(**conditions)

    def contrast(
        self, *, column: str, baseline: str, group_to_compare: str
    ) -> pd.Series:
        """Compare two levels using the encoding of the fitted design."""
        return self._design.require_formula().contrast(
            column=column,
            baseline=baseline,
            group_to_compare=group_to_compare,
        )

    # Plot adapted from pertpy 9829c1a2, MIT (third_party/pertpy-LICENSE.txt).
    def plot_disp_ests(
        self,
        *,
        ymin: float | None = None,
        cv: bool = False,
        gene_col: str = "black",
        fit_col: str = "red",
        final_col: str = "dodgerblue",
        legend: bool = True,
        xlabel: str | None = None,
        ylabel: str | None = None,
        log: str = "xy",
        point_size: float = 0.45,
        return_fig: bool = False,
        **kwargs,
    ) -> "Figure | None":
        """Plot gene-wise, fitted, and final dispersion estimates."""
        from matplotlib import pyplot as plt
        from matplotlib.lines import Line2D

        dds = self.dds

        if xlabel is None:
            xlabel = "mean of normalized counts"
        if ylabel is None:
            ylabel = "coefficient of variation" if cv else "dispersion"

        px = np.asarray(dds.var["_normed_means"])
        sel = px > 0
        px = px[sel]

        py = np.asarray(dds.var["genewise_dispersions"])[sel]
        if cv:
            py = np.sqrt(py)

        if ymin is None:
            positive = py[(py > 0) & np.isfinite(py)]
            ymin = 10 ** np.floor(np.log10(np.min(positive)) - 0.1)

        py_plot = np.maximum(py, ymin)

        fig, ax = plt.subplots(dpi=300)

        below = py < ymin
        above = ~below

        if above.any():
            ax.scatter(
                px[above],
                py_plot[above],
                facecolor=gene_col,
                edgecolors="none",
                s=point_size * 20,
                marker="o",
                **kwargs,
            )

        if below.any():
            ax.scatter(
                px[below],
                py_plot[below],
                facecolor=gene_col,
                edgecolors="none",
                s=point_size * 20,
                marker="v",
                **kwargs,
            )

        outliers = np.asarray(
            dds.var.get(
                "_outlier_genes",
                pd.Series(False, index=dds.var_names),
            )
        )[sel]

        final_disp = np.asarray(dds.var["dispersions"])[sel]
        final_y = np.sqrt(final_disp) if cv else final_disp

        ax.scatter(
            px,
            final_y,
            s=point_size * (20 + 20 * outliers.astype(int)),
            facecolor=np.where(outliers, "none", final_col),
            edgecolors=np.where(outliers, final_col, "none").tolist(),
        )

        fitted_disp = np.asarray(dds.var["fitted_dispersions"])[sel]
        fitted_y = np.sqrt(fitted_disp) if cv else fitted_disp

        ax.scatter(
            px,
            fitted_y,
            facecolor=fit_col,
            edgecolors="none",
            marker="o",
            s=point_size * 20,
        )

        if "x" in log:
            ax.set_xscale("log")
        if "y" in log:
            ax.set_yscale("log")

        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)

        if legend:
            handles = [
                Line2D(
                    [0], [0], marker="o", linestyle="", color=gene_col, label="gene-est"
                ),
                Line2D(
                    [0], [0], marker="o", linestyle="", color=fit_col, label="fitted"
                ),
                Line2D(
                    [0], [0], marker="o", linestyle="", color=final_col, label="final"
                ),
            ]
            ax.legend(handles=handles, loc="lower right", frameon=True)

        plt.tight_layout(pad=2.0)

        if return_fig:
            return fig

        plt.show()
        return None

    def test_contrasts(
        self,
        contrasts: np.ndarray | pd.Series | Mapping[str | None, np.ndarray | pd.Series],
        *,
        alpha: float = 0.05,
        lfc_shrink: str | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """Return p-value-ordered Wald results with PyDESeq2's adjusted p-values."""
        from pydeseq2.ds import DeseqStats

        tables = []
        for name, vector in self._design.contrasts(contrasts):
            result = DeseqStats(self.dds, contrast=vector, alpha=alpha, **kwargs)
            result.summary()
            if lfc_shrink is not None:
                result.lfc_shrink(coeff=lfc_shrink)
            table = result.results_df.rename(
                columns={
                    "pvalue": "p_value",
                    "padj": "adj_p_value",
                    "log2FoldChange": "log_fc",
                },
            ).sort_values("p_value")
            tables.append(
                table.rename_axis("variable").reset_index().assign(contrast=name)
            )
        return pd.concat(tables)


def fit_pydeseq2_expression(
    adata: AnnData,
    *,
    design: str | np.ndarray | pd.DataFrame,
    layer: str | None = None,
    mask: str | None = None,
    n_cpus: int | None = None,
    **kwargs,
) -> PyDeseq2ExpressionFit:
    """Fit PyDESeq2 with Cook's-distance refitting enabled."""
    from pydeseq2.dds import DeseqDataSet
    from pydeseq2.default_inference import DefaultInference

    if kwargs.get("design_factors") is not None:
        raise ValueError("Specify the model in design instead of design_factors")
    adata, counts = selected_counts(adata, layer=layer, mask=mask)
    design = ExpressionDesign.from_samples(adata.obs, design)
    if n_cpus is None:
        n_cpus = (
            len(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else (os.cpu_count() or 1)
        )
    counts = counts.toarray() if issparse(counts) else counts.copy()
    selected = AnnData(X=counts, obs=adata.obs.copy(), var=adata.var.copy())
    dataset = DeseqDataSet(
        adata=selected,
        design=design.frame.copy(),
        refit_cooks=True,
        inference=DefaultInference(n_cpus=n_cpus),
        **kwargs,
    )
    dataset.deseq2()
    return PyDeseq2ExpressionFit(dataset, design)
