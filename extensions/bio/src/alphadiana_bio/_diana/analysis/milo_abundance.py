"""Milo neighborhood construction and differential abundance on observed cells."""

from __future__ import annotations

import random
import re
import warnings
from collections.abc import Sequence
from typing import Literal

import numpy as np
import pandas as pd
from anndata import AnnData
from scipy.sparse import csr_matrix
from scipy.stats import false_discovery_control

from alphadiana.analysis._milo_statistics import _nb_lrt, _tmm_factors, _weighted_bh
from alphadiana.analysis._random_intercept import (
    parse_random_effects,
    random_effect_codes,
)

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _closest_to_median(embedding, row_bounds, columns):
    closest = np.empty(len(row_bounds) - 1, dtype=np.int64)
    sizes = np.diff(row_bounds)
    if (sizes == 0).any():
        raise ValueError("A sampled cell has no neighbors in the connectivity graph")
    for size in np.unique(sizes):
        same_size = np.flatnonzero(sizes == size)
        for rows in np.array_split(same_size, -(-same_size.size // 1024)):
            neighbors = columns[row_bounds[rows, None] + np.arange(size)]
            coordinates = embedding[neighbors]
            median = np.median(coordinates, axis=1).astype(np.float64)
            coordinates = coordinates.astype(np.float64)
            distances = -2 * (coordinates @ median[..., None])[..., 0]
            distances += np.einsum("mkd,mkd->mk", coordinates, coordinates)
            distances += np.einsum("md,md->m", median, median)[:, None]
            # Match the float32 rounding used to resolve distance ties upstream.
            if embedding.dtype == np.float32:
                distances = distances.astype(np.float32)
            nearest = np.sqrt(np.maximum(distances, 0)).argmin(axis=1)
            closest[rows] = neighbors[np.arange(len(rows)), nearest]
    return closest


def make_milo_neighborhoods(
    cells: AnnData,
    *,
    neighbors_key: str | None = None,
    prop: float = 0.1,
    seed: int = 0,
    copy: bool = False,
) -> AnnData | None:
    """Sample and refine neighborhoods from a stored Scanpy neighbor graph.

    Write binary cell-by-neighborhood membership in `obsm['nhoods']` and
    center flags and distances in `obs`. Columns follow the center cells'
    input order. With `copy=True`, write to and return a copy of `cells`.
    """
    if not 0 <= prop <= 1:
        raise ValueError("prop must be between 0 and 1")
    if not cells.obs_names.is_unique:
        raise ValueError("Cell names must be unique")
    metadata = cells.uns.get(
        "neighbors" if neighbors_key is None else neighbors_key, {}
    )
    rep = metadata.get("params", {}).get("use_rep")
    if rep is None:
        rep = "X_pca" if "X_pca" in cells.obsm else "X"
    embedding = cells.X if rep == "X" and rep not in cells.obsm else cells.obsm[rep]
    if embedding is None:
        raise ValueError("The neighbor graph requires cell coordinates in X or obsm")
    if hasattr(embedding, "toarray"):
        embedding = embedding.toarray()
    embedding = np.asarray(embedding)
    prefix = f"{neighbors_key}_" if neighbors_key is not None else ""
    graph = csr_matrix(cells.obsp[prefix + "connectivities"], copy=True)
    distances = csr_matrix(cells.obsp[prefix + "distances"])
    graph.data[graph.data != 0] = 1
    n_sampled = int(np.round(cells.n_obs * prop))
    sampled = sorted(random.Random(seed).sample(range(cells.n_obs), n_sampled))
    rows, columns = graph[sampled, :].nonzero()
    row_bounds = np.searchsorted(rows, np.arange(n_sampled + 1))
    centers = np.unique(_closest_to_median(embedding, row_bounds, columns))
    graph.setdiag(1)

    sampled_flags = np.zeros(cells.n_obs, dtype=int)
    center_flags = np.zeros(cells.n_obs, dtype=int)
    kth_distance = np.zeros(cells.n_obs, dtype=float)
    sampled_flags[sampled] = 1
    center_flags[centers] = 1
    if centers.size:
        kth_distance[centers] = distances[centers, :].max(axis=1).toarray().ravel()

    result = cells.copy() if copy else cells
    result.obsm["nhoods"] = graph[:, centers]
    result.obs["nhood_ixs_random"] = sampled_flags
    result.obs["nhood_ixs_refined"] = center_flags
    result.obs["nhood_kth_distance"] = kth_distance
    result.uns["nhood_neighbors_key"] = neighbors_key
    result.uns["nhood_center_ids"] = cells.obs_names[centers].tolist()
    return result if copy else None


def _membership_centers(cells: AnnData) -> pd.Index:
    if "nhood_center_ids" in cells.uns:
        return pd.Index(cells.uns["nhood_center_ids"])
    return cells.obs_names[cells.obs["nhood_ixs_refined"] == 1]


def count_milo_neighborhoods(cells: AnnData, *, sample_col: str) -> AnnData:
    """Return sparse sample-by-neighborhood counts and center metadata.

    Sample order follows the dummy encoding of `cells.obs[sample_col]`.
    Neighborhood order follows the columns of `cells.obsm['nhoods']`.
    """
    memberships = csr_matrix(cells.obsm["nhoods"])
    dummies = pd.get_dummies(cells.obs[sample_col])
    sample_names = dummies.columns
    if not sample_names.astype(str).is_unique:
        raise ValueError("Sample names must remain unique when converted to strings")
    if memberships.dtype == np.bool_:
        memberships = memberships.astype(np.int64)
    counts = memberships.T.dot(csr_matrix(dummies.to_numpy())).T
    centers = _membership_centers(cells)
    samples = AnnData(counts, obs=pd.DataFrame(index=sample_names))
    samples.var["index_cell"] = centers
    samples.var["kth_distance"] = cells.obs.loc[
        centers, "nhood_kth_distance"
    ].to_numpy()
    samples.uns["sample_col"] = sample_col
    return samples


def _memberships(cells, neighborhoods):
    centers = _membership_centers(cells)
    if list(centers) != neighborhoods.var["index_cell"].tolist():
        raise ValueError("Neighborhood center cells must match the count matrix order")
    memberships = csr_matrix(cells.obsm["nhoods"])
    if memberships.dtype == np.bool_:
        memberships = memberships.astype(np.int64)
    return memberships


def _contrast_vector(columns, contrast, reference_levels):
    r_names = {
        name.replace("[T.", "").replace("[", "").replace("]", ""): name
        for name in columns
    }
    weights = pd.Series(0.0, index=columns)
    for sign, term in re.findall(r"([+-]?)\s*([^+-]+)", contrast):
        name = term.strip()
        if name in r_names:
            weights[r_names[name]] += -1.0 if sign == "-" else 1.0
        elif name not in reference_levels:
            raise ValueError(
                f"Contrast term {name!r} does not match a coefficient: {sorted(r_names)}"
            )
    return weights.to_numpy()


def _check_residual_df(matrix, design):
    matrix = np.asarray(matrix, dtype=float)
    rank = np.linalg.matrix_rank(matrix) if matrix.size else 0
    if matrix.shape[0] <= rank:
        raise ValueError(
            f"Design {design!r} leaves no residual degrees of freedom. "
            "Use biological replicate IDs in sample_col."
        )


def _pydeseq2_abundance(counts, lib_size, metadata, design, contrast, reference_levels):
    from alphadiana.analysis._milo_statistics import log_cpm

    try:
        from pydeseq2.dds import DeseqDataSet
    except ImportError as error:
        raise ImportError(
            "Install alphadiana[bio-milo-pydeseq2] for Milo's PyDESeq2 solver"
        ) from error

    dds = DeseqDataSet(
        counts=pd.DataFrame(counts.T, index=metadata.index),
        metadata=metadata,
        design=design,
    )
    matrix = dds.obsm["design_matrix"]
    _check_residual_df(matrix, design)
    effective_lib_size = lib_size * _tmm_factors(counts, lib_size)
    factors = effective_lib_size / np.exp(np.mean(np.log(effective_lib_size)))
    normalized = counts.T / factors[:, None]
    dds.obs["size_factors"] = factors
    dds.layers["normed_counts"] = normalized
    dds.var["_normed_means"] = normalized.mean(axis=0)
    dds.fit_genewise_dispersions()
    dds.fit_dispersion_trend()
    dds.fit_dispersion_prior()
    dds.fit_MAP_dispersions()

    weights = (
        np.eye(matrix.shape[1])[-1]
        if contrast is None
        else _contrast_vector(matrix.columns, contrast, reference_levels)
    )
    logfc, pvalues = _nb_lrt(
        counts,
        effective_lib_size,
        matrix.to_numpy(dtype=float),
        weights,
        dds.var["dispersions"].to_numpy(),
    )
    return pd.DataFrame(
        {
            "logFC": logfc,
            "logCPM": log_cpm(counts),
            "PValue": pvalues,
            "FDR": false_discovery_control(pvalues),
        }
    )


def _edger_abundance(counts, lib_size, metadata, design, contrast):
    try:
        from rpy2.robjects import default_converter, numpy2ri, pandas2ri
        from rpy2.robjects.packages import PackageNotInstalledError, importr
        from rpy2.robjects.vectors import FloatVector
    except (ImportError, OSError, ValueError) as error:
        raise ImportError("Milo edgeR requires alphadiana[bio-edger] and R") from error

    with default_converter.context():
        try:
            edger = importr("edgeR")
            limma = importr("limma")
            stats = importr("stats")
            base = importr("base")
        except PackageNotInstalledError as error:
            raise ImportError(
                "Install Bioconductor edgeR and limma for Milo"
            ) from error

        with (default_converter + pandas2ri.converter).context() as converter:
            metadata_r = converter.py2rpy(metadata)
        matrix = stats.model_matrix(object=stats.formula(design), data=metadata_r)
        _check_residual_df(matrix, design)
        with (default_converter + numpy2ri.converter).context() as converter:
            counts_r = converter.py2rpy(counts)
        dge = edger.DGEList(counts=counts_r, lib_size=FloatVector(lib_size))
        dge = edger.calcNormFactors(dge, method="TMM")
        dge = edger.estimateDisp(dge, matrix)
        fit = edger.glmQLFit(dge, matrix, robust=True, legacy=True)
        if contrast is None:
            test = edger.glmQLFTest(fit, coef=np.asarray(matrix).shape[1])
        else:
            weights = limma.makeContrasts(contrasts=contrast, levels=matrix.colnames)
            test = edger.glmQLFTest(fit, contrast=weights)
        with (default_converter + pandas2ri.converter + numpy2ri.converter).context():
            # Preserve the test metadata that accompanies the table in topTags.
            table = base.as_data_frame(edger.topTags(test, sort_by="none", n=np.inf))
        table = pd.DataFrame(table)
        table.columns = table.columns.str.removeprefix("table.")
        return table


def _mixed_abundance(
    counts,
    lib_size,
    metadata,
    design,
    contrast,
    references,
    random_effects,
    reml,
    max_iter,
    tol,
):
    from formulaic_contrasts import FormulaicContrasts

    from alphadiana.analysis._milo_glmm import fit_nb_glmm_nhoods

    matrix = FormulaicContrasts(metadata, design).design_matrix
    _check_residual_df(matrix, design)
    indicators = []
    for variable in random_effects:
        codes, n_levels = random_effect_codes(metadata, variable)
        indicators.append((variable, np.eye(n_levels)[codes]))
    results = fit_nb_glmm_nhoods(
        counts,
        matrix.to_numpy(dtype=float),
        indicators,
        np.log(lib_size),
        contrast=None
        if contrast is None
        else _contrast_vector(matrix.columns, contrast, references),
        reml=reml,
        max_iter=max_iter,
        tol=tol,
    )
    fitted = results["logFC"].notna()
    unidentified = int((~fitted).sum())
    if unidentified:
        warnings.warn(
            f"{unidentified} of {len(results)} neighborhood effects are not identifiable.",
            RuntimeWarning,
            stacklevel=3,
        )
    unconverged = int((~results["Converged"] & fitted).sum())
    if unconverged:
        warnings.warn(
            f"{unconverged} of {int(fitted.sum())} neighborhood fits did not converge. "
            "Check Converged before interpreting those results.",
            RuntimeWarning,
            stacklevel=3,
        )
    return results


def _sample_covariates(cells, neighborhoods, covariates):
    sample_col = neighborhoods.uns["sample_col"]
    sample_columns = list(dict.fromkeys([*covariates, sample_col]))
    samples = cells.obs[sample_columns].dropna(subset=[sample_col]).drop_duplicates()
    samples.index = samples[sample_col].astype(str).rename(None)
    names = neighborhoods.obs_names.astype(str)
    samples = samples.loc[samples.index.isin(names)]
    if not samples.index.is_unique:
        raise ValueError(
            "Each sample must have a single value for every design covariate"
        )
    return samples.reindex(names)


def add_milo_sample_covariates(
    cells: AnnData, neighborhoods: AnnData, *, covariates: Sequence[str]
) -> pd.DataFrame:
    """Store cell metadata with a unique value per sample in sample order."""
    sample_col = neighborhoods.uns["sample_col"]
    columns = list(dict.fromkeys(covariates))
    samples = _sample_covariates(cells, neighborhoods, columns)
    if samples[sample_col].isna().any():
        missing = samples.index[samples[sample_col].isna()].tolist()
        raise ValueError(f"Samples missing from cell observations: {missing}")
    for column in columns:
        if column != sample_col and samples[column].dtype == object:
            samples[column] = samples[column].astype("category")
    existing = neighborhoods.obs.drop(columns=samples.columns, errors="ignore")
    neighborhoods.obs = pd.concat([existing, samples], axis=1)
    return neighborhoods.obs


def fit_milo_abundance(
    cells: AnnData,
    neighborhoods: AnnData,
    *,
    design: str,
    model_contrasts: str | None = None,
    subset_samples: list[str] | None = None,
    add_intercept: bool = True,
    reml: bool = True,
    max_iter: int = 50,
    tol: float = 1e-5,
    solver: Literal["pydeseq2", "edger"] = "pydeseq2",
) -> pd.DataFrame:
    """Fit a sample-level Milo design and return neighborhood statistics.

    `neighborhoods` is the result of `count_milo_neighborhoods`. Each sample
    needs one value for every design covariate in `cells.obs`. A term such
    as `(1 | donor)` fits a negative binomial mixed model. Fixed-effects
    models use PyDESeq2 dispersion estimates or edgeR with `solver='edger'`.
    Save sample covariates and all result columns back to `neighborhoods`.
    """
    if solver not in ("pydeseq2", "edger"):
        raise ValueError(f"Unknown Milo solver: {solver!r}")
    fixed, random_effects = parse_random_effects(design)
    terms = (item.strip() for item in re.split(r"[+*:~]", fixed))
    covariates = list(
        dict.fromkeys(
            [term for term in terms if term not in {"", "0", "1"}] + random_effects
        )
    )
    samples = _sample_covariates(cells, neighborhoods, covariates)

    counts = csr_matrix(neighborhoods.X).T.toarray()
    lib_size = counts.sum(axis=0)
    keep_samples = lib_size > 0
    if subset_samples is not None:
        keep_samples &= neighborhoods.obs_names.isin(subset_samples)
    if not keep_samples.any():
        raise ValueError("No samples with counts remain in the Milo design")
    selected_samples = samples.loc[keep_samples]
    if selected_samples.isna().any(axis=None):
        raise ValueError(
            "Samples with counts must have values for every design covariate"
        )
    metadata = selected_samples[covariates].copy()
    categorical = metadata.select_dtypes(include="category").columns
    for column in categorical:
        metadata[column] = metadata[column].cat.remove_unused_categories()
    factors = metadata.select_dtypes(exclude="number").columns
    references = {
        f"{column}{metadata[column].astype('category').cat.categories[0]}"
        for column in factors
    }
    keep_neighborhoods = counts[:, keep_samples].sum(axis=1) > 0
    filtered = counts[np.ix_(keep_neighborhoods, keep_samples)]
    lib_size = lib_size[keep_samples]
    fixed = fixed if fixed.startswith("~") else f"~{fixed}"
    if not add_intercept or model_contrasts is not None:
        fixed += " + 0"
    if not random_effects:
        metadata = metadata.astype(dict.fromkeys(factors, "category"))

    if random_effects:
        result = _mixed_abundance(
            filtered,
            lib_size,
            metadata,
            fixed,
            model_contrasts,
            references,
            random_effects,
            reml,
            max_iter,
            tol,
        )
    elif solver == "edger":
        result = _edger_abundance(filtered, lib_size, metadata, fixed, model_contrasts)
    else:
        result = _pydeseq2_abundance(
            filtered, lib_size, metadata, fixed, model_contrasts, references
        )

    result.index = neighborhoods.var_names[keep_neighborhoods]
    result = result.reindex(neighborhoods.var_names)
    with np.errstate(divide="ignore", invalid="ignore"):
        weights = 1 / neighborhoods.var["kth_distance"].to_numpy(dtype=float)
        adjusted = _weighted_bh(result["PValue"].to_numpy(dtype=float), weights)
    result["SpatialFDR"] = pd.Series(adjusted, index=result.index).fillna(1)
    old_columns = set(neighborhoods.uns.get("da_nhoods_columns", ()))
    old_columns.update(result.columns)
    previous = neighborhoods.var.drop(columns=list(old_columns), errors="ignore")
    neighborhoods.var = pd.concat([previous, result], axis=1)
    neighborhoods.obs = samples
    neighborhoods.uns["da_nhoods_columns"] = list(result.columns)
    return result
