"""Reproduce the observed-cohort analysis from pertpy's Zhang tutorial."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from alphadiana.analysis.cell_type_composition import count_cell_types, prepare_sccoda
from alphadiana.analysis.group_distances import GroupDistance
from alphadiana.analysis.sccoda import fit_sccoda, update_sccoda_effects

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.figure import Figure

# Adapted from the pertpy Zhang tutorial. MIT, see third_party/pertpy-LICENSE.txt.
_CELL_TYPES = {
    "t_Bfoc": "B cell",
    "t_Bmem": "B cell",
    "t_Bn": "B cell",
    "t_CD4": "CD4 T cell",
    "t_CD8": "CD8 T cell",
    "t_ILC": "ILC cell",
    "t_Tact": "Activated T cell",
    "t_Tn": "Naive T cell",
    "t_Tprf": "Proliferating T cell",
    "t_cDC": "Dendritic cell",
    "t_mDC": "Dendritic cell",
    "t_macro": "Macrophage",
    "t_mast": "Mast cell",
    "t_mono": "Monocyte",
    "t_pB": "B cell",
    "t_pDC": "Dendritic cell",
}
_RESPONSES = {"PR": "Partial response", "SD": "Stable disease"}


def prepare_zhang_cells(cells: AnnData) -> AnnData:
    """Select tumor response cohorts and reproduce PCA, neighbors and UMAP."""
    import scanpy as sc

    obs = cells.obs
    selected = (
        obs["Origin"].eq("t")
        & obs["Group"].ne("Progression")
        & obs["Efficacy"].isin(_RESPONSES)
        & obs["Cluster"].ne("Mix")
    )
    cohort = cells[selected].copy()
    cohort.obs["Efficacy"] = cohort.obs["Efficacy"].map(_RESPONSES)
    cohort.obs["Timepoint"] = cohort.obs["Group"].copy()
    cohort.obs["Group"] = [
        f"{timepoint.split('-')[0]}-treat., {response}"
        for timepoint, response in zip(
            cohort.obs["Timepoint"], cohort.obs["Efficacy"], strict=True
        )
    ]

    sc.pp.filter_genes(cohort, min_cells=10)
    sc.pp.normalize_total(cohort, target_sum=1e4)
    sc.pp.log1p(cohort)
    sc.pp.highly_variable_genes(cohort, n_top_genes=4000, flavor="seurat_v3")
    cohort.raw = cohort
    cohort = cohort[:, cohort.var["highly_variable"]]
    sc.pp.scale(cohort, max_value=10)
    sc.tl.pca(cohort, svd_solver="arpack")
    sc.pp.neighbors(cohort)
    sc.tl.umap(cohort)
    cohort.obs["Celltype"] = [
        next(
            (
                name
                for prefix, name in _CELL_TYPES.items()
                if cluster.startswith(prefix)
            ),
            "n.a.",
        )
        for cluster in cohort.obs["Cluster"]
    ]
    cohort.strings_to_categoricals()
    return cohort


def plot_zhang_umaps(cells: AnnData) -> dict[str, Figure]:
    """Draw the three original views of the observed tumor-cell UMAP."""
    import scanpy as sc

    return {
        column: sc.pl.umap(cells, color=column, show=False, return_fig=True)
        for column in ("Treatment", "Group", "Celltype")
    }


def zhang_treatment_cohorts(cells: AnnData) -> dict[str, AnnData]:
    """Keep clusters present in every observed response group within each treatment."""
    cohorts = {}
    for treatment in ("Chemo", "Anti-PD-L1+Chemo"):
        cohort = cells[cells.obs["Treatment"] == treatment]
        counts = pd.crosstab(cohort.obs["Cluster"], cohort.obs["Group"])
        common = counts.index[(counts > 0).all(axis=1)]
        cohorts[treatment] = cohort[cohort.obs["Cluster"].isin(common)]
    return cohorts


def zhang_group_distances(cells: AnnData) -> dict[str, pd.DataFrame]:
    """Compute the three MSE heatmap inputs in the full cohort's group order."""
    distance = GroupDistance("mse", obsm_key="X_pca")
    tables = {"All": distance.pairwise(cells, groupby="Group")}
    order = tables["All"].index
    for treatment, cohort in zhang_treatment_cohorts(cells).items():
        tables[treatment] = distance.pairwise(cohort, groupby="Group").loc[order, order]
    return tables


def plot_zhang_distances(tables: dict[str, pd.DataFrame]) -> dict[str, Figure]:
    """Draw the three distance heatmaps with one shared color scale."""
    import seaborn as sns
    from matplotlib import pyplot as plt

    lower = min(table.min(axis=None) for table in tables.values())
    upper = max(table.max(axis=None) for table in tables.values())
    figures = {}
    for name, table in tables.items():
        figure, ax = plt.subplots(figsize=(4, 3.5))
        sns.heatmap(
            table, annot=True, fmt=".2f", vmin=lower, vmax=upper, cmap="Reds", ax=ax
        )
        figures[name] = figure
    return figures


def prepare_zhang_composition(
    cells: AnnData, *, reference_group: str | None = None
) -> AnnData:
    """Prepare the full-cohort reference plot or one treatment comparison."""
    counts = count_cell_types(
        cells, cell_type="Cluster", sample="Sample", covariate_obs=["Group"]
    )
    formula = (
        "Group"
        if reference_group is None
        else f"C(Group, Treatment({reference_group!r}))"
    )
    cell_type = "automatic" if reference_group is None else "t_mono-FCN1"
    return prepare_sccoda(
        counts,
        formula=formula,
        reference_cell_type=cell_type,
        automatic_reference_absence_threshold=0.1,
    )


def fit_zhang_composition(
    cells: AnnData, *, reference_group: str
) -> tuple[AnnData, pd.DataFrame]:
    """Fit the tutorial's scCODA contrast and return its credible effects table."""
    fitted = fit_sccoda(
        prepare_zhang_composition(cells, reference_group=reference_group)
    )
    _, effects = update_sccoda_effects(fitted, est_fdr=0.1)
    parameters = ["log2-fold change", "Final Parameter"]
    table = pd.DataFrame(
        {
            key: []
            for key in (
                "log2-fold change",
                "Cell Type",
                "Reference",
                "Comp. Group",
                "Final Parameter",
            )
        }
    )
    for group in cells.obs["Group"].unique():
        if group == reference_group:
            continue
        contrast = f"C(Group, Treatment({reference_group!r}))[T.{group}]"
        credible = effects.loc[contrast, parameters]
        credible = credible.loc[credible["Final Parameter"] != 0].assign(
            **{
                "Cell Type": lambda rows: rows.index,
                "Reference": reference_group,
                "Comp. Group": group,
            }
        )
        table = pd.concat([table, credible])
    return fitted, table
