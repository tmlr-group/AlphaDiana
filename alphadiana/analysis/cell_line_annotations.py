"""Attach published cell line measurements to observed samples."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd
from scipy import sparse, stats

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.figure import Figure

CellLineSource = Literal["depmap", "cancerrxgene"]

_ASSETS = {
    "depmap": (
        "depmap_23Q4_info.csv",
        "6b77a73209ce3faaa7442dbd947d8e08ddcb08b538c36fe820163f9cff321341",
    ),
    "cancerrxgene": (
        "cancerrxgene_info.csv",
        "0053bbc4e0d26703b1b7a126de53279cf40046e435cff84a135b6bb1d2563dff",
    ),
    "sanger_genes": (
        "genes_info.csv",
        "708644b165d37a0072d1599f89c92dc806c64fe920c8d0db9f1b4f68ba66d409",
    ),
    "sanger_bulk_rna": (
        "rnaseq_sanger_info.csv",
        "cb31c630be08dfc7d50c029e88a1b9ceb16f6cfcd6b5744828cce0bde8cda179",
    ),
    "broad_bulk_rna": (
        "rnaseq_depmap_info.csv",
        "91ec603dfb1f7642a8eb86cb26a0abb0dafddd3346db3dcdb5f29cac00ba400c",
    ),
    "sanger_proteomics": (
        "proteomics_info.csv",
        "1b61230685f7bab17a34769e5f76f1508bb41db0e509c56a832f46e16a7a0adb",
    ),
    "gdsc_1": (
        "gdsc1_info.csv",
        "6d30f01524200ea1732c1a1062ff83a2c3a5deeedb986dad1b713d3d9ea9eea6",
    ),
    "gdsc_2": (
        "gdsc2_info.csv",
        "ff54f8e6de644316418f8f9dd31dcd26db99c969ae38bfa5e698f3e20c930d06",
    ),
    "prism": (
        "prism_info.csv",
        "88d1013506e0cd6f191a51c5f3fdd3fb2be54f8afb4e19a5d1f8538e81fbfec8",
    ),
}


# File formats and output fields follow pertpy 9829c1a2 (MIT).
def load_cell_line_reference(
    source: str, *, path: str | Path | None = None
) -> pd.DataFrame:
    """Read a named public snapshot or a caller-supplied table in its format."""
    if source not in _ASSETS:
        raise ValueError(f"Unknown cell line reference {source!r}")
    if path is None:
        import pooch

        filename, digest = _ASSETS[source]
        path = pooch.retrieve(
            f"https://exampledata.scverse.org/pertpy/{filename}",
            known_hash=f"sha256:{digest}",
            path=pooch.os_cache("alphadiana") / "metadata",
            fname=filename,
        )
    if source == "depmap":
        return (
            pd.read_csv(path)
            .reset_index()
            .rename(columns={"CellLineName": "cell_line_name"})
        )
    if source == "sanger_genes":
        return pd.read_csv(path)
    if source == "sanger_bulk_rna":
        # The original Sanger values include whitespace and are retained as text.
        return pd.read_csv(path, index_col=0, dtype="unicode")
    if source == "prism":
        responses = pd.read_csv(
            path,
            index_col=0,
            usecols=["broad_id", "depmap_id", "name", "ic50", "ec50", "auc"],
        ).dropna(subset=["depmap_id", "name"])
        return responses.groupby(["depmap_id", "name"]).mean().reset_index()
    return pd.read_csv(path, index_col=0)


def lookup_cell_line_reference(
    reference: pd.DataFrame,
    identifiers: Sequence[str | int],
    *,
    reference_id: str | None = None,
) -> pd.Series:
    """Return one match flag per ID against a column or the reference index."""
    catalog = reference.index if reference_id is None else reference[reference_id]
    query = pd.Index(identifiers, name="identifier")
    return pd.Series(query.isin(catalog.dropna()), index=query, name="matched")


def _require_matches(query: pd.Series, reference: pd.Index | pd.Series) -> None:
    if not (query.notna() & query.isin(reference)).any():
        raise ValueError(f"No cell line identifiers matched obs[{query.name!r}]")


def annotate_cell_lines(
    adata: AnnData,
    *,
    source: CellLineSource = "depmap",
    query_id: str | None = None,
    reference_id: str | None = None,
    fetch: Sequence[str] | None = None,
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Join source columns to observations while preserving existing columns."""
    if source == "depmap":
        if query_id is None:
            query_id = "DepMap_ID"
        if reference_id is None:
            reference_id = "ModelID"
    elif source == "cancerrxgene":
        if query_id is None:
            query_id = "stripped_cell_line_name"
        if reference_id is None:
            reference_id = "stripped_cell_line_name"
    else:
        raise ValueError(f"Unknown cell line annotation source {source!r}")

    obs = adata.obs
    query = obs[query_id]
    reference = load_cell_line_reference(source, path=path)
    keys = reference[reference_id]
    _require_matches(query, keys)
    reference = reference.loc[keys.notna() & keys.isin(query), :].set_index(
        reference_id
    )
    if not reference.index.is_unique:
        raise ValueError(f"Reference contains duplicate matches for {reference_id!r}")
    if fetch is not None:
        reference = reference.loc[:, [key for key in fetch if key != reference_id]]
    reference = reference.loc[:, ~reference.columns.isin(obs.columns)]
    aligned = reference.reindex(query).set_axis(obs.index)
    if copy:
        adata = adata.copy()
    adata.obs = pd.concat([obs, aligned], axis=1)
    return adata


def annotate_bulk_rna(
    adata: AnnData,
    *,
    source: Literal["broad", "sanger"] = "sanger",
    query_id: str | None = None,
    gene_identifier: Literal["gene_name", "gene_ID", "both"] = "gene_ID",
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Attach aligned bulk expression in `obsm["bulk_rna_{source}"]`."""
    if source not in ("broad", "sanger"):
        raise ValueError(f"Unknown bulk RNA source {source!r}")
    if gene_identifier not in ("gene_name", "gene_ID", "both"):
        raise ValueError(f"Unknown gene identifier format {gene_identifier!r}")
    if query_id is None:
        query_id = "cell_line_name" if source == "sanger" else "DepMap_ID"
    query = adata.obs[query_id]
    expression = load_cell_line_reference(f"{source}_bulk_rna", path=path)
    if source == "broad" and gene_identifier == "gene_ID":
        expression.columns = [
            column.split(" (")[1].split(")")[0] if "(" in column else column
            for column in expression.columns
        ]
    elif source == "broad" and gene_identifier == "gene_name":
        expression.columns = [column.split(" (")[0] for column in expression.columns]
    _require_matches(query, expression.index)
    aligned = expression.reindex(query).set_axis(adata.obs_names)
    if copy:
        adata = adata.copy()
    adata.obsm[f"bulk_rna_{source}"] = aligned
    return adata


def annotate_protein_expression(
    adata: AnnData,
    *,
    query_id: str = "cell_line_name",
    reference_id: Literal["model_name", "model_id"] = "model_name",
    protein_information: Literal["protein_intensity", "zscore"] = "protein_intensity",
    protein_id: Literal["uniprot_id", "symbol"] = "uniprot_id",
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Attach the measured Sanger proteomics matrix to observations."""
    query = adata.obs[query_id]
    proteins = load_cell_line_reference("sanger_proteomics", path=path)
    _require_matches(query, proteins[reference_id])
    matrix = proteins.pivot(
        index=reference_id, columns=protein_id, values=protein_information
    )
    aligned = matrix.reindex(query).set_axis(adata.obs_names)
    if copy:
        adata = adata.copy()
    adata.obsm[f"proteomics_{protein_information}"] = aligned
    return adata


def annotate_gdsc_response(
    adata: AnnData,
    *,
    dataset: Literal["gdsc_1", "gdsc_2"] = "gdsc_1",
    query_id: str = "cell_line_name",
    reference_id: Literal[
        "cell_line_name", "sanger_model_id", "cosmic_id"
    ] = "cell_line_name",
    query_perturbation: str = "perturbation",
    reference_perturbation: Literal["drug_name", "drug_id"] = "drug_name",
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Attach fitted log IC50 and AUC for observed cell-line/drug pairs."""
    if dataset not in ("gdsc_1", "gdsc_2"):
        raise ValueError(f"Unknown GDSC dataset {dataset!r}")
    query = adata.obs[[query_id, query_perturbation]]
    response = load_cell_line_reference(dataset, path=path)
    _require_matches(query[query_id], response[reference_id])
    values = response.set_index([reference_id, reference_perturbation])[
        ["ln_ic50", "auc"]
    ].add_suffix("_gdsc")
    return _annotate_response(adata, query, values, query.columns, copy=copy)


def annotate_prism_response(
    adata: AnnData,
    *,
    query_id: str = "DepMap_ID",
    query_perturbation: str = "perturbation",
    path: str | Path | None = None,
    copy: bool = False,
) -> AnnData:
    """Attach fitted IC50, EC50 and AUC with case-insensitive drug names."""
    query = adata.obs[[query_id, query_perturbation]].assign(
        **{query_perturbation: lambda frame: frame[query_perturbation].str.lower()}
    )
    response = load_cell_line_reference("prism", path=path)
    _require_matches(query[query_id], response["depmap_id"])
    values = (
        response.assign(name=response["name"].str.lower())
        .set_index(["depmap_id", "name"])[["ic50", "ec50", "auc"]]
        .add_suffix("_prism")
    )
    return _annotate_response(adata, query, values, (query_id,), copy=copy)


def _annotate_response(
    adata: AnnData,
    query: pd.DataFrame,
    values: pd.DataFrame,
    leading_columns: Sequence[str],
    *,
    copy: bool,
) -> AnnData:
    obs = adata.obs
    keys = pd.MultiIndex.from_frame(query)
    relevant = values.loc[values.index.isin(keys)]
    if not relevant.index.is_unique:
        raise ValueError(
            "Reference contains duplicate measurements for an observed pair"
        )
    aligned = relevant.reindex(keys).set_axis(obs.index)
    result = obs.assign(**aligned)
    other_columns = result.columns.difference(leading_columns, sort=False)
    result = result.loc[:, [*leading_columns, *other_columns]]
    if result.index.name is None:
        result = result.rename_axis("original_index")
    if copy:
        adata = adata.copy()
    adata.obs = result
    return adata


def correlate_cell_line_profiles(
    adata: AnnData,
    *,
    identifier: str = "DepMap_ID",
    metadata_key: str = "bulk_rna_broad",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return Pearson coefficients and p-values for matched and missing rows."""
    metadata = adata.obsm[metadata_key]
    if not isinstance(metadata, pd.DataFrame):
        raise TypeError("Reference profiles must be a DataFrame with feature names")
    if not metadata.columns.equals(adata.var_names):
        raise ValueError("Reference profiles must use the observed feature order")
    ids = adata.obs[identifier]
    present = ~metadata.isna().all(axis=1)
    matched = metadata.loc[present].to_numpy()
    observed = adata.X
    if observed is None:
        raise ValueError("Observed profiles must be present in adata.X")

    results = []
    for rows in (present, ~present):
        query = observed[rows.to_numpy()]
        if sparse.issparse(query):
            query = query.toarray()
        corr = np.empty((len(query), len(matched)))
        pvals = np.empty_like(corr)
        # Limit the size of the temporary broadcast across pairs of cell lines.
        for start in range(0, len(query), 64):
            chunk = slice(start, start + 64)
            result = stats.pearsonr(
                query[chunk, np.newaxis, :], matched[np.newaxis, :, :], axis=-1
            )
            corr[chunk], pvals[chunk] = result.statistic, result.pvalue
        results.extend(
            pd.DataFrame(
                matrix, index=ids[rows].tolist(), columns=ids[present].tolist()
            )
            for matrix in (corr, pvals)
        )
    matched_corr, matched_pvals, missing_corr, missing_pvals = results
    return matched_corr, matched_pvals, missing_corr, missing_pvals


def plot_cell_line_correlation(
    adata: AnnData,
    correlations: pd.DataFrame,
    p_values: pd.DataFrame,
    *,
    identifier: str = "DepMap_ID",
    metadata_key: str = "bulk_rna_broad",
    subset_identifier: str | int | Sequence[str] | Sequence[int] | None = None,
    include_unmatched: bool = False,
) -> Figure:
    """Plot paired expression and optionally retain unmatched rows as masked points."""
    from matplotlib import pyplot as plt

    metadata = adata.obsm[metadata_key]
    present = ~metadata.isna().all(axis=1).to_numpy()
    ids = adata.obs[identifier].to_numpy()
    positions = np.flatnonzero(present)
    xlabel, ylabel = metadata_key, "Baseline"
    corr_label, p_label = "Mean pearson correlation", "Mean p-value"
    if subset_identifier is not None:
        subset = (
            [subset_identifier]
            if isinstance(subset_identifier, (str, int))
            else list(subset_identifier)
        )
        if not subset:
            raise ValueError("The cell line selection is empty")
        if all(isinstance(value, str) for value in subset):
            if not pd.Index(subset).isin(ids[present]).all():
                raise ValueError("The cell line selection must have reference profiles")
            positions = np.flatnonzero(present & np.isin(ids, subset))
        else:
            positions = np.asarray(subset)
            if (
                not np.issubdtype(positions.dtype, np.integer)
                or not ((positions >= 0) & (positions < len(ids))).all()
                or not present[positions].all()
            ):
                raise ValueError("The cell line selection must have reference profiles")
        corr_label, p_label = "Pearson correlation", "P-value"
        if len(positions) == 1:
            name = ids[positions[0]]
            xlabel, ylabel = f"{xlabel}: {name}", f"{ylabel}: {name}"

    paired = np.cumsum(present)[positions] - 1
    plot_rows = (
        slice(None) if include_unmatched and subset_identifier is None else positions
    )
    observed = adata.X[plot_rows]
    if sparse.issparse(observed):
        observed = observed.toarray()
    figure, axes = plt.subplots()
    axes.scatter(x=metadata.iloc[plot_rows], y=observed)
    axes.set(xlabel=xlabel, ylabel=ylabel)
    axes.text(
        0.05,
        0.95,
        f"{corr_label}: {np.mean(np.diag(correlations)[paired]):.4f}\n"
        f"{p_label}: {np.mean(np.diag(p_values)[paired]):.4f}",
        fontsize=10,
        transform=axes.transAxes,
        verticalalignment="top",
        bbox={
            "boxstyle": "round",
            "alpha": 0.5,
            "facecolor": "white",
            "edgecolor": "black",
        },
    )
    return figure
