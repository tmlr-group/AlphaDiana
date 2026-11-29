"""Analyze the observed McFarland drug-response and cell-line study."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from alphadiana.analysis.cell_line_annotations import (
    annotate_bulk_rna,
    annotate_cell_lines,
    annotate_gdsc_response,
    correlate_cell_line_profiles,
)
from alphadiana.analysis.drug_annotations import annotate_mechanism_of_action
from alphadiana.analysis.pseudobulk import aggregate_pseudobulk

if TYPE_CHECKING:
    from pathlib import Path

    from anndata import AnnData
    from matplotlib.figure import Figure

# Adapted from the pertpy McFarland tutorial. MIT, see third_party/pertpy-LICENSE.txt.
_DEPMAP_COLUMNS = (
    "cell_line_name",
    "Age",
    "OncotreePrimaryDisease",
    "SangerModelID",
    "OncotreeLineage",
)


def prepare_mcfarland_cells(cells: AnnData) -> AnnData:
    """Keep observed drug-treated cells and retain counts for differential expression."""
    import scanpy as sc

    result = cells[cells.obs["perturbation_type"].eq("drug")].copy()
    sc.pp.filter_genes(result, min_cells=30)
    result.layers["raw_counts"] = result.X.copy()
    sc.pp.normalize_total(result)
    sc.pp.log1p(result)
    sc.pp.neighbors(result)
    sc.pp.pca(result)
    sc.tl.umap(result)
    return result


def annotate_mcfarland_cells(
    cells: AnnData,
    *,
    depmap_path: str | Path | None = None,
    moa_path: str | Path | None = None,
    gdsc1_path: str | Path | None = None,
    gdsc2_path: str | Path | None = None,
) -> None:
    """Add the tutorial's cell-line, mechanism, target and drug-sensitivity fields."""
    from anndata import AnnData

    fields = {
        "moa",
        "target",
        "ln_ic50_gdsc",
        "auc_gdsc",
        "ln_ic50_GDSC1",
        "ln_ic50_GDSC2",
    }
    conflicts = fields.intersection(cells.obs.columns)
    if conflicts:
        raise ValueError(
            f"Annotation output columns already exist: {sorted(conflicts)}"
        )
    annotations = AnnData(obs=cells.obs.copy())
    annotate_cell_lines(annotations, fetch=_DEPMAP_COLUMNS, path=depmap_path)
    if "CellLineName" not in annotations.obs:
        annotations.obs = annotations.obs.rename(
            columns={"cell_line_name": "CellLineName"}
        )
    annotate_mechanism_of_action(annotations, path=moa_path)
    control = annotations.obs["perturbation"].eq("control")
    for name in ("moa", "target"):
        annotations.obs[name] = (
            annotations.obs[name].astype(object).mask(control, "Control")
        )
    for number, dataset, path in ((1, "gdsc_1", gdsc1_path), (2, "gdsc_2", gdsc2_path)):
        annotate_gdsc_response(
            annotations,
            dataset=dataset,
            query_id="SangerModelID",
            reference_id="sanger_model_id",
            path=path,
        )
        annotations.obs[f"ln_ic50_GDSC{number}"] = annotations.obs.pop("ln_ic50_gdsc")
    cells.obs = annotations.obs


def mcfarland_baseline_profiles(
    cells: AnnData, *, broad_rna_path: str | Path | None = None
) -> AnnData:
    """Aggregate control expression and align it with measured Broad RNA profiles."""
    import scanpy as sc

    pseudobulk = aggregate_pseudobulk(
        cells, target_col="CellLineName", groups_col="perturbation"
    )
    baseline = pseudobulk[pseudobulk.obs["perturbation"].eq("control")].copy()
    baseline.obs_names = baseline.obs_names.str.replace("_control", "", regex=False)
    annotate_bulk_rna(baseline, source="broad", path=broad_rna_path)
    metadata = baseline.obsm["bulk_rna_broad"]
    baseline = baseline[:, baseline.var["ensembl_id"].isin(metadata.columns)].copy()
    baseline.obsm["bulk_rna_broad"] = metadata.loc[:, baseline.var["ensembl_id"]]
    sc.pp.log1p(baseline)
    return baseline


def correlate_mcfarland_baselines(
    baseline: AnnData,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return the tutorial's matched and unmatched profile correlations and p-values."""
    from anndata import AnnData

    aligned = AnnData(
        X=baseline.X,
        obs=baseline.obs,
        var=baseline.var.set_index("ensembl_id"),
        obsm={"bulk_rna_broad": baseline.obsm["bulk_rna_broad"]},
    )
    return correlate_cell_line_profiles(aligned)


def mcfarland_log_fold_changes(
    cells: AnnData, *, compound: str = "Dabrafenib"
) -> pd.DataFrame:
    """Run edgeR on observed cell lines with at least 20 cells and both conditions."""
    from alphadiana.analysis.expression_edger import fit_edger_expression

    observed = cells[cells.obs["perturbation"].isin(["control", compound])]
    effects = {}
    for cell_line in observed.obs["SangerModelID"].dropna().unique():
        subset = observed[observed.obs["SangerModelID"].eq(cell_line)]
        if subset.n_obs < 20 or subset.obs["perturbation"].nunique() != 2:
            continue
        model = fit_edger_expression(subset, design="~perturbation", layer="raw_counts")
        contrast = model.contrast(
            column="perturbation", baseline="control", group_to_compare=compound
        )
        effects[cell_line] = model.test_contrasts(contrast).set_index("variable")[
            "log_fc"
        ]
    return pd.DataFrame.from_dict(effects, orient="index").reindex(
        columns=cells.var_names
    )


def mcfarland_sensitivity_input(
    cells: AnnData,
    log_fold_changes: pd.DataFrame,
    *,
    compound: str = "Dabrafenib",
    gdsc_dataset: int = 2,
) -> tuple[pd.Series, pd.DataFrame]:
    """Align observed log fold changes with the same cell lines' measured log IC50."""
    if gdsc_dataset not in (1, 2):
        raise ValueError("Select GDSC dataset 1 or 2")
    column = f"ln_ic50_GDSC{gdsc_dataset}"
    rows = cells.obs["perturbation"].isin(["control", compound])
    sensitivity = (
        cells.obs.loc[rows, ["SangerModelID", column]].drop_duplicates().dropna()
    )
    values = sensitivity.set_index("SangerModelID")[column]
    lines = log_fold_changes.index[log_fold_changes.index.isin(values.index)]
    if not values.loc[lines].index.is_unique:
        raise ValueError("Each included cell line must have one measured log IC50")
    return values.loc[lines], log_fold_changes.loc[lines]


def regress_mcfarland_sensitivity(
    sensitivity: pd.Series, effects: pd.DataFrame
) -> pd.DataFrame:
    """Fit per-gene OLS and adjust slope and intercept p-values independently."""
    import statsmodels.api as sm

    if not sensitivity.index.equals(effects.index):
        raise ValueError(
            "Sensitivity and expression effects must use the same cell-line order"
        )
    values = sensitivity.to_numpy(dtype=float, na_value=np.nan)
    matrix = effects.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise ValueError("Measured log IC50 values must be finite")
    if not np.isfinite(matrix).all():
        raise ValueError("Aligned log fold changes must be finite")
    if len(values) < 3 or np.ptp(values) == 0:
        raise ValueError(
            "Sensitivity regression requires at least three cell lines and varying IC50"
        )
    design = sm.add_constant(values)
    records = {}
    for gene, response in zip(effects.columns, matrix.T, strict=True):
        if not response.any():
            continue
        fit = sm.OLS(response, design).fit()
        records[gene] = (
            gene,
            fit.params[1],
            fit.params[0],
            fit.pvalues[1],
            fit.pvalues[0],
        )
    columns = ["gene", "slope", "intercept", "slope_pval", "intercept_pval"]
    results = pd.DataFrame.from_dict(records, orient="index", columns=columns)
    results = results.loc[results["slope"].ne(0) | results["intercept"].ne(0)].copy()
    terms = ("slope", "intercept")
    for term in terms:
        key = f"{term}_pval_corrected"
        pvalues = results[f"{term}_pval"].to_numpy(dtype=float)
        valid = np.isfinite(pvalues)
        adjusted = np.full(len(pvalues), np.nan)
        if valid.any():
            adjusted[valid] = sm.stats.multipletests(pvalues[valid], method="fdr_bh")[1]
        results[key] = adjusted
    for term in terms:
        key = f"{term}_pval_corrected"
        results[f"-log10({key})"] = -np.log10(results[key])
    return results


def plot_mcfarland_sensitivity(
    sensitivity: pd.Series,
    effects: pd.DataFrame,
    *,
    gene: str,
) -> Figure:
    """Draw one gene's observed log fold changes against measured log IC50."""
    import seaborn as sns
    from matplotlib import pyplot as plt

    if not sensitivity.index.equals(effects.index):
        raise ValueError(
            "Sensitivity and expression effects must use the same cell-line order"
        )
    figure, axis = plt.subplots(figsize=(4, 4))
    values = effects[gene]
    sns.scatterplot(x=sensitivity, y=values, ax=axis)
    sns.regplot(x=sensitivity, y=values, scatter=False, color="red", ax=axis)
    axis.set(xlabel=sensitivity.name, ylabel=f"logfc_{gene}")
    return figure


def plot_mcfarland_baseline_regression(baseline: AnnData) -> Figure:
    """Plot pooled observed and Broad expression with the tutorial's 99% interval."""
    import seaborn as sns
    from matplotlib import pyplot as plt
    from scipy.sparse import issparse

    observed = baseline.X.toarray() if issparse(baseline.X) else baseline.X
    points = pd.DataFrame(
        {
            "Bulk RNA Broad": baseline.obsm["bulk_rna_broad"].to_numpy().ravel(),
            "Baseline": observed.ravel(),
        }
    )
    figure, axis = plt.subplots()
    sns.regplot(
        x="Bulk RNA Broad",
        y="Baseline",
        data=points,
        ci=99,
        scatter_kws={"s": 2, "alpha": 0.05},
        line_kws={"color": "red", "label": "Linear regression"},
        ax=axis,
    )
    axis.legend()
    return figure


def plot_mcfarland_volcano(
    results: pd.DataFrame, *, term: Literal["intercept", "slope"]
) -> Figure:
    """Draw the significant directions for one of the tutorial's two OLS terms."""
    import seaborn as sns
    from adjustText import adjust_text
    from matplotlib import patheffects
    from matplotlib import pyplot as plt
    from matplotlib.ticker import MaxNLocator

    effect_limit, probability_limit = {"intercept": (0.5, 0.05), "slope": (0.1, 0.1)}[
        term
    ]
    probability_key = f"{term}_pval_corrected"
    source = results.loc[:, [term, probability_key, "gene"]].dropna(
        subset=[term, probability_key]
    )
    if source.empty:
        raise ValueError("No finite effects and adjusted p-values to plot")
    significance = -np.log10(probability_limit)
    source["nlog10"] = -np.log10(source[probability_key].replace(0, 1e-323))
    source["rank"] = source["nlog10"] * source[term]
    significant = source["nlog10"] > significance
    source["color"] = np.select(
        [
            significant & (source[term] > effect_limit),
            significant & (source[term] < -effect_limit),
        ],
        ["Up", "Down"],
        default="not DE",
    )
    palette = {"not DE": "gray", "Up": "#D62728", "Down": "#1F77B4"}
    order = [label for label in palette if label in source["color"].values]
    figure, axis = plt.subplots(figsize=(5, 5))
    sns.scatterplot(
        x=term,
        y="nlog10",
        data=source,
        hue="color",
        hue_order=order,
        palette=palette,
        ax=axis,
    )
    axis.axhline(significance, zorder=1, c="k", lw=2, ls="--")
    for threshold in (effect_limit, -effect_limit):
        axis.axvline(threshold, zorder=1, c="k", lw=2, ls="--")
    axis.set_ylim(0, source["nlog10"].max() + 1)
    axis.xaxis.set_major_locator(MaxNLocator(integer=True))

    ranked = source.sort_values("rank")
    labels = pd.concat([ranked.tail(5), ranked.head(5)])
    texts = [
        axis.text(
            row[term],
            row["nlog10"],
            row["gene"],
            fontsize=10,
            path_effects=[patheffects.withStroke(linewidth=3, foreground="w")],
        )
        for _, row in labels.iterrows()
    ]
    adjust_text(
        texts, ax=axis, arrowprops={"arrowstyle": "-", "color": "k", "zorder": 5}
    )

    for spine in axis.spines.values():
        spine.set_linewidth(2)
    for name in ("top", "right"):
        axis.spines[name].set_visible(False)
    axis.tick_params(width=2)
    axis.tick_params(axis="x", labelsize=10)
    axis.tick_params(axis="y", labelsize=11)
    axis.set_xlabel(term, size=15)
    axis.set_ylabel(f"-$log_{{10}}$ {probability_key}", size=15)
    axis.legend(loc=1, bbox_to_anchor=(1.6, 1), frameon=False)
    return figure
