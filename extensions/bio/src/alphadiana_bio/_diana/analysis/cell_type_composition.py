"""Cell-type counts and model inputs for compositional abundance analysis."""

from __future__ import annotations

import warnings
from collections.abc import Sequence

import numpy as np
import pandas as pd
from anndata import AnnData
from scipy.sparse import issparse

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def count_cell_types(
    cells: AnnData,
    *,
    cell_type: str,
    sample: str | Sequence[str],
    covariate_obs: Sequence[str] = (),
    covariate_uns: str | None = None,
    covariate_df: pd.DataFrame | None = None,
) -> AnnData:
    """Count each cell type per biological sample and join sample covariates.

    A sequence of sample columns defines a composite identifier. Covariates
    from cell observations must be constant within a sample. The returned
    AnnData contains samples in first-observed order in `obs` and cell types in
    `var`.
    """
    sample_columns = [sample] if isinstance(sample, str) else list(sample)
    if not sample_columns:
        raise ValueError("Provide at least one sample identifier column")
    covariates = list(dict.fromkeys([*sample_columns, *covariate_obs]))
    obs = cells.obs[list(dict.fromkeys([cell_type, *covariates]))]
    sample_values = obs[sample_columns]
    if sample_values.isna().any(axis=None):
        raise ValueError("Sample identifiers must be present for every cell")
    ids = sample_values.astype(str).agg("-".join, axis=1).rename("scCODA_sample_id")
    if sample_values.drop_duplicates().shape[0] != ids.nunique():
        raise ValueError("Composite sample identifiers must be unique")

    counts = (
        pd.DataFrame({"sample": ids, "cell_type": obs[cell_type]})
        .value_counts()
        .unstack(level="cell_type")
        .fillna(0)
    )
    sample_order = pd.Index(ids.unique(), name=counts.index.name)
    counts = counts.reindex(sample_order.intersection(counts.index, sort=False))
    metadata = [pd.DataFrame(index=counts.index)]
    if covariate_uns is not None:
        metadata.append(pd.DataFrame(cells.uns[covariate_uns], index=counts.index))

    grouped = obs[covariates].groupby(ids, observed=True)
    unique_counts = grouped.nunique().max()
    complete = [column for column in covariates if unique_counts[column] == 1]
    for skipped in set(covariates).difference(complete):
        warnings.warn(
            f"Skipping {skipped!r} because it has no unique value per sample.",
            RuntimeWarning,
            stacklevel=2,
        )
    metadata.append(grouped[complete].first())
    if covariate_df is not None:
        if not covariate_df.index.is_unique or set(covariate_df.index) != set(
            counts.index
        ):
            raise ValueError("covariate_df must have one row for each counted sample")
        metadata.append(covariate_df.reindex(counts.index))

    sample_frame = pd.concat(metadata, axis=1).reindex(counts.index)
    if not sample_frame.columns.is_unique:
        raise ValueError("Sample covariate names must be unique across sources")
    sample_frame.index = sample_frame.index.astype(str).rename(None)
    features = counts.sum().rename("n_cells").to_frame()
    features.index = features.index.astype(str).rename(cell_type)
    return AnnData(counts.to_numpy(), obs=sample_frame, var=features)


def _prepare_composition(
    counts: AnnData,
    *,
    formula: str,
    reference_cell_type: str,
    automatic_reference_absence_threshold: float,
) -> AnnData:
    from patsy import dmatrix

    if counts.n_obs == 0 or counts.n_vars < 2 or counts.X is None:
        raise ValueError(
            "Composition models require samples and at least two cell types"
        )
    if not counts.obs_names.is_unique or not counts.var_names.is_unique:
        raise ValueError("Sample and cell-type names must be unique")
    matrix = (counts.X.toarray() if issparse(counts.X) else counts.X).astype(np.float64)
    if not np.isfinite(matrix).all() or (matrix < 0).any():
        raise ValueError("Cell counts must be finite and non-negative")
    totals = matrix.sum(axis=1, keepdims=True)
    if (totals == 0).any():
        raise ValueError("Every sample must contain at least one cell")
    if not 0 <= automatic_reference_absence_threshold <= 1:
        raise ValueError(
            "automatic_reference_absence_threshold must be between 0 and 1"
        )

    design = dmatrix(formula, counts.obs, NA_action="raise")
    covariates = design.design_info.column_names[1:]
    if not covariates:
        raise ValueError(
            "Composition formula must include at least one covariate after the intercept"
        )
    if reference_cell_type == "automatic":
        present = (matrix == 0).mean(axis=0) < automatic_reference_absence_threshold
        if not present.any():
            raise ValueError("No cell type meets the reference presence threshold")
        relative = matrix / totals
        with np.errstate(invalid="ignore"):
            dispersion = relative.var(axis=0) / relative.mean(axis=0)
        minimum = dispersion[present].min()
        reference_index = int(np.flatnonzero(dispersion == minimum)[0])
    else:
        if reference_cell_type not in counts.var_names:
            raise ValueError(f"Unknown reference cell type: {reference_cell_type!r}")
        reference_index = int(counts.var_names.get_loc(reference_cell_type))

    matrix[matrix == 0] = 0.5
    totals = matrix.sum(axis=1)
    if np.allclose(totals, 1.0):
        warnings.warn(
            "Composition models require absolute cell counts.",
            UserWarning,
            stacklevel=3,
        )
    prepared = counts.copy()
    prepared.X = matrix
    prepared.obsm["covariate_matrix"] = np.asarray(design[:, 1:], dtype=np.float64)
    prepared.obsm["sample_counts"] = totals
    prepared.uns["scCODA_params"] = {
        "formula": formula,
        "reference_cell_type": prepared.var_names[reference_index],
        "reference_index": reference_index,
        "automatic_reference_absence_threshold": automatic_reference_absence_threshold,
        "covariate_names": covariates,
        "sample_names": prepared.obs_names.tolist(),
        "cell_type_names": prepared.var_names.tolist(),
        "mcmc": {"init_params": []},
    }
    return prepared


def prepare_sccoda(
    counts: AnnData,
    *,
    formula: str,
    reference_cell_type: str = "automatic",
    automatic_reference_absence_threshold: float = 0.05,
) -> AnnData:
    """Prepare a copy of sample-level counts for the scCODA model."""
    prepared = _prepare_composition(
        counts,
        formula=formula,
        reference_cell_type=reference_cell_type,
        automatic_reference_absence_threshold=automatic_reference_absence_threshold,
    )
    prepared.uns["scCODA_params"].update(
        {
            "param_names": [
                "sigma_d",
                "b_offset",
                "ind_raw",
                "alpha",
                "ind",
                "b_raw",
                "beta",
                "concentration",
                "prediction",
            ],
            "model_type": "classic",
            "select_type": "spikeslab",
        }
    )
    return prepared


def _check_composition_axes(data: AnnData) -> None:
    params = data.uns["scCODA_params"]
    if not (
        data.obs_names.equals(pd.Index(params["sample_names"]))
        and data.var_names.equals(pd.Index(params["cell_type_names"]))
    ):
        raise ValueError("Sample and cell-type axes must retain their prepared order")


def _expected_samples(
    fitted: AnnData, baseline: np.ndarray, effects: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mean_total = np.mean(np.sum(fitted.X, axis=1))
    alpha = np.exp(baseline)
    alpha_sample = alpha / np.sum(alpha) * mean_total
    beta_sample = []
    for row in effects.reshape(-1, fitted.n_vars):
        expected = np.exp(baseline + row)
        beta_sample.append(expected / np.sum(expected) * mean_total)
    beta_sample = np.asarray(beta_sample)
    return (
        alpha_sample,
        beta_sample.ravel(),
        np.log2(beta_sample / alpha_sample).ravel(),
    )


def _effect_key(covariate: str) -> str:
    # AnnData reserves slashes in H5AD group keys.
    return "effect_df_" + covariate.replace("%", "%25").replace("/", "%2F")
