"""Run scCODA and summarize posterior effects on cell-type composition."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from alphadiana.analysis.cell_type_composition import (
    _check_composition_axes,
    _effect_key,
    _expected_samples,
)

if TYPE_CHECKING:
    from anndata import AnnData
    from xarray import DataTree

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def fit_sccoda(
    prepared: AnnData,
    *,
    algorithm: Literal["NUTS", "HMC"] = "NUTS",
    num_samples: int | None = None,
    num_warmup: int | None = None,
    seed: int | None = None,
    progress_bar: bool = False,
    **kernel_options,
) -> AnnData:
    """Fit prepared compositions and return a copy with posterior and tables.

    NUTS defaults to 1,000 warmup steps, 10,000 samples, and seed 0. HMC
    defaults to 5,000 warmup steps, 20,000 samples, and a random seed.
    Additional keyword arguments configure the NumPyro kernel.
    """
    from alphadiana.analysis._coda_engine import (
        fit_composition,
        sccoda_initial_values,
        sccoda_model,
    )

    data = fit_composition(
        prepared,
        sccoda_model,
        sccoda_initial_values,
        model_type="classic",
        algorithm=algorithm,
        num_samples=num_samples,
        num_warmup=num_warmup,
        seed=seed,
        progress_bar=progress_bar,
        kernel_options=kernel_options,
    )
    update_sccoda_effects(data)
    return data


def sccoda_arviz(
    fitted: AnnData,
    *,
    seed: int | None = None,
    num_prior_samples: int = 500,
    posterior_predictive: bool = True,
) -> DataTree:
    """Read labeled posterior arrays and optional diagnostics from a saved fit."""
    from alphadiana.analysis._coda_engine import composition_arviz, sccoda_model

    params = fitted.uns["scCODA_params"]
    if params.get("model_type") != "classic":
        raise ValueError("sccoda_arviz requires an scCODA fit")
    _check_composition_axes(fitted)
    cell_types = fitted.var_names.tolist()
    reference = params["reference_index"]
    coeff_dims = ["covariate", "cell_type_nb"]
    observation_dims = ["obs", "cell_type"]
    dims = {
        "alpha": ["cell_type"],
        "sigma_d": ["covariate", "0"],
        "b_offset": coeff_dims,
        "ind_raw": coeff_dims,
        "ind": coeff_dims,
        "b_raw": coeff_dims,
        "beta": ["covariate", "cell_type"],
        "counts": observation_dims,
        "concentrations": observation_dims,
        "predictions": observation_dims,
    }
    coords = {
        "cell_type": cell_types,
        "cell_type_nb": cell_types[:reference] + cell_types[reference + 1 :],
        "covariate": params["covariate_names"],
        "obs": fitted.obs_names.tolist(),
    }
    return composition_arviz(
        fitted,
        sccoda_model,
        dims=dims,
        coords=coords,
        seed=seed,
        num_prior_samples=num_prior_samples,
        posterior_predictive=posterior_predictive,
    )


def _inclusion_threshold(probability: np.ndarray, est_fdr: float) -> float:
    for cutoff in np.unique(probability[probability > 0]):
        # Ranked order preserves the reference operation at the FDR boundary.
        selected = np.sort(probability[probability >= cutoff])[::-1]
        if np.mean(1 - selected) < est_fdr:
            return float(np.floor(1000 * cutoff) / 1000)
    return 1.0


def _summarize_sccoda(
    fitted: AnnData,
    *,
    est_fdr: float = 0.05,
    hdi_prob: float | None = None,
    **summary_options,
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    import arviz as az

    if not 0 <= est_fdr <= 1:
        raise ValueError("est_fdr must be between 0 and 1")
    archive = sccoda_arviz(fitted, num_prior_samples=0, posterior_predictive=False)
    options = dict(summary_options)
    if hdi_prob is not None:
        options.update(ci_prob=hdi_prob, ci_kind="hdi")
    basic = pd.DataFrame(
        az.summary(data=archive, var_names=["alpha", "beta"], kind="stats", **options)
    )
    cell_types = fitted.var_names.tolist()
    params = fitted.uns["scCODA_params"]
    covariates = params["covariate_names"]
    intercepts = basic.iloc[: len(cell_types)].copy()
    intercepts.index = pd.Index(cell_types, name="Cell Type")
    effects = basic.iloc[len(cell_types) :].copy()
    effects.index = pd.MultiIndex.from_product(
        [covariates, cell_types], names=["Covariate", "Cell Type"]
    )
    intervals = [name for name in intercepts.columns if re.search("hdi|eti", name)]
    renamed = {
        name: re.sub(
            r"(hdi|eti)(\d+)_(lb|ub)",
            lambda m: f"{m[1].upper()} {m[2]}% {'lower' if m[3] == 'lb' else 'upper'}",
            name,
        )
        for name in intervals
    }

    samples = params["mcmc"]["samples"]
    beta = np.asarray(samples["beta"])
    included = np.abs(beta) > 1e-3
    included_count = included.sum(axis=0)
    probability = (included_count / beta.shape[0]).ravel()
    final = np.zeros(included_count.size)
    for covariate, cell_type in np.ndindex(included_count.shape):
        mask = included[:, covariate, cell_type]
        if mask.any():
            final[covariate * len(cell_types) + cell_type] = beta[
                mask, covariate, cell_type
            ].mean()

    threshold = _inclusion_threshold(probability, est_fdr)
    effects["Final Parameter"] = np.where(probability >= threshold, final, 0)
    effects["Inclusion probability"] = probability
    intercepts["Final Parameter"] = intercepts["mean"].astype(float)
    baseline, by_covariate, log_fold = _expected_samples(
        fitted,
        intercepts["Final Parameter"].to_numpy(),
        effects["Final Parameter"].to_numpy(),
    )
    intercepts["Expected Sample"] = baseline
    effects["Expected Sample"] = by_covariate
    effects["log2-fold change"] = log_fold

    indicator = np.asarray(samples["ind"]).copy()
    indicator[indicator < 1e-3] = np.nan
    selected = az.from_dict(
        {"posterior": {"b_raw_sel": (np.asarray(samples["b_raw"]) * indicator)[None]}}
    )
    conditional = az.summary(
        data=selected, kind="stats", var_names=["b_raw_sel"], skipna=True, **options
    )
    for name in intervals:
        bounds = (
            conditional[name]
            .to_numpy(dtype=float, na_value=np.nan)
            .reshape(len(covariates), -1)
        )
        effects[name] = np.insert(bounds, params["reference_index"], 0, axis=1).ravel()

    columns = {"sd": "SD", **renamed}
    return (
        intercepts[["Final Parameter", *intervals, "sd", "Expected Sample"]].rename(
            columns=columns
        ),
        effects[
            [
                "Final Parameter",
                *intervals,
                "sd",
                "Inclusion probability",
                "Expected Sample",
                "log2-fold change",
            ]
        ].rename(columns=columns),
        threshold,
    )


def summarize_sccoda(
    fitted: AnnData,
    *,
    est_fdr: float = 0.05,
    hdi_prob: float | None = None,
    **summary_options,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return intercept and effect tables at the requested expected FDR."""
    intercepts, effects, _ = _summarize_sccoda(
        fitted, est_fdr=est_fdr, hdi_prob=hdi_prob, **summary_options
    )
    return intercepts, effects


def update_sccoda_effects(
    fitted: AnnData,
    *,
    est_fdr: float = 0.05,
    hdi_prob: float | None = None,
    **summary_options,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Recalculate and store effect tables without rerunning the sampler."""
    intercepts, effects, threshold = _summarize_sccoda(
        fitted, est_fdr=est_fdr, hdi_prob=hdi_prob, **summary_options
    )
    params = fitted.uns["scCODA_params"]
    fitted.varm["intercept_df"] = intercepts.copy()
    for covariate in params["covariate_names"]:
        fitted.varm[_effect_key(covariate)] = effects.loc[covariate]
    params["threshold_prob"] = threshold
    params["est_fdr"] = est_fdr
    return intercepts, effects


def credible_sccoda_effects(
    fitted: AnnData, *, est_fdr: float | None = None
) -> pd.Series:
    """Return the credibility decision for every covariate and cell type."""
    if est_fdr is not None:
        _, effects = summarize_sccoda(fitted, est_fdr=est_fdr)
    else:
        _check_composition_axes(fitted)
        params = fitted.uns["scCODA_params"]
        if "samples" not in params["mcmc"]:
            raise ValueError("Run fit_sccoda before reading credible effects")
        covariates = params["covariate_names"]
        effects = pd.concat(
            [fitted.varm[_effect_key(name)] for name in covariates],
            keys=covariates,
            names=["Covariate", "Cell Type"],
        )
    return effects["Final Parameter"] != 0
