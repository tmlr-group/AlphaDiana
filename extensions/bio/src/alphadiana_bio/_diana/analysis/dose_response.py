"""Measure and fit dose responses from observed cell profiles."""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.optimize import curve_fit
from scipy.special import expit

from alphadiana.analysis._cell_grouping import carry_constant_obs
from alphadiana.analysis.group_distances import GroupDistance

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.figure import Figure

# Hill curve parameterization adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _log_dose(dose: np.ndarray) -> np.ndarray:
    """Natural logarithm of the doses, with -inf for a zero dose."""
    log_dose = np.full_like(dose, -np.inf, dtype=float)
    np.log(dose, out=log_dose, where=dose > 0)
    return log_dose


def _four_parameter_logistic(
    dose: np.ndarray,
    e0: float,
    emax: float,
    log_midpoint: float,
    hill_coefficient: float,
) -> np.ndarray:
    """Calculate predicted responses at the given doses from four-parameter Hill curve parameters."""
    fraction = expit(hill_coefficient * (_log_dose(dose) - log_midpoint))
    return e0 + (emax - e0) * fraction


def _four_parameter_logistic_jacobian(
    dose: np.ndarray,
    e0: float,
    emax: float,
    log_midpoint: float,
    hill_coefficient: float,
) -> np.ndarray:
    """Calculate the derivatives of :func:`_four_parameter_logistic` with respect to each of its parameters."""
    log_ratio = _log_dose(dose) - log_midpoint
    fraction = expit(hill_coefficient * log_ratio)
    sensitivity = (emax - e0) * fraction * (1 - fraction)
    log_ratio[dose == 0] = 0
    return np.column_stack(
        (
            1 - fraction,
            fraction,
            -hill_coefficient * sensitivity,
            sensitivity * log_ratio,
        )
    )


def _fit_hill(doses: np.ndarray, responses: np.ndarray) -> dict[str, float | bool]:
    """Fit a four-parameter Hill curve to one perturbation's responses."""
    unique_doses, dose_index = np.unique(doses, return_inverse=True)
    if unique_doses.size < 4:
        raise ValueError("at least four distinct dose values are required.")
    response_offset = float(np.min(responses))
    response_scale = float(np.ptp(responses))
    if response_scale == 0:
        raise ValueError("the response is constant.")

    responses = (responses - response_offset) / response_scale
    mean_response = np.bincount(dose_index, weights=responses) / np.bincount(dose_index)
    e0_guess, emax_guess = float(mean_response[0]), float(mean_response[-1])
    positive = unique_doses > 0
    halfway_distance = np.abs(mean_response[positive] - (e0_guess + emax_guess) / 2)
    midpoint_guess = float(unique_doses[positive][np.argmin(halfway_distance)])

    parameters, covariance = curve_fit(
        _four_parameter_logistic,
        doses,
        responses,
        p0=(e0_guess, emax_guess, np.log(midpoint_guess), 1.0),
        jac=_four_parameter_logistic_jacobian,
        bounds=((-np.inf, -np.inf, -np.inf, np.finfo(float).eps), np.inf),
        absolute_sigma=True,
        maxfev=20_000,
    )
    e0, emax, log_midpoint, hill_coefficient = parameters
    midpoint = float(np.exp(log_midpoint))
    residual_sum_squares = float(
        np.sum((responses - _four_parameter_logistic(doses, *parameters)) ** 2)
    )
    total_sum_squares = float(np.sum((responses - responses.mean()) ** 2))
    positive_doses = doses[doses > 0]

    # Check conditioning before scaling covariance by residual variance, which may be zero.
    degrees_of_freedom = len(responses) - len(parameters)
    if (
        degrees_of_freedom <= 0
        or not np.isfinite(covariance).all()
        or np.linalg.matrix_rank(covariance) < len(parameters)
    ):
        midpoint_standard_error = np.nan
    else:
        residual_variance = residual_sum_squares / degrees_of_freedom
        midpoint_standard_error = midpoint * np.sqrt(
            float(covariance[2, 2]) * residual_variance
        )

    return {
        "e0": float(e0 * response_scale + response_offset),
        "emax": float(emax * response_scale + response_offset),
        "slope": float(hill_coefficient),
        "ec50": midpoint,
        "ec50_se": float(midpoint_standard_error),
        "r_squared": 1 - residual_sum_squares / total_sum_squares,
        "ec50_in_range": bool(positive_doses.min() < midpoint < positive_doses.max()),
    }


def dose_response(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    dose_col: str = "dose",
    reference_key: str = "control",
    metric: str = "edistance",
    layer_key: str | None = None,
    embedding_key: str | None = None,
    **distance_options,
) -> AnnData:
    """Report each observed target-dose group's distance to controls and mean expression."""
    import scanpy as sc

    obs = adata.obs
    output_columns = {"distance", "n_obs_aggregated"}
    if output_columns.intersection((target_col, dose_col)):
        raise ValueError(
            "The distance and n_obs_aggregated columns are reserved for results"
        )
    keys = obs[[target_col, dose_col]]
    if keys[target_col].isna().any():
        raise ValueError("Every observation must have a target label")
    separator = "\x1f"
    labels = keys[target_col].astype(str)
    doses = keys[dose_col].astype(str)
    reference = labels.eq(reference_key)
    if keys.loc[~reference, dose_col].isna().any():
        raise ValueError("Treated observations must have dose labels")
    if reference.all() or not reference.any():
        raise ValueError(
            "Dose response requires controls and at least one treated group"
        )
    if (
        labels.str.contains(separator, regex=False).any()
        or doses.str.contains(separator, regex=False).any()
    ):
        raise ValueError("Target and dose labels cannot contain the group separator")
    group_column = "_dose_group"
    if group_column in obs:
        raise ValueError(f"Reserved observation column {group_column!r} already exists")
    groups = labels.str.cat(doses, sep=separator).mask(reference, reference_key)
    grouped = adata.copy()
    grouped.obs[group_column] = pd.Categorical(groups)

    distance = GroupDistance(metric, layer_key=layer_key, obsm_key=embedding_key)
    distances = distance.onesided_distances(
        grouped, groupby=group_column, selected_group=reference_key, **distance_options
    )
    if isinstance(distances, tuple):
        distances = distances[0]

    treated = grouped[~reference.to_numpy()]
    result = sc.get.aggregate(treated, by=group_column, func="mean", layer=layer_key)
    result.X = result.layers.pop("mean")
    carry_constant_obs(
        result,
        treated.obs.drop(columns=list(output_columns), errors="ignore"),
        [group_column],
    )
    result.obs["distance"] = distances.reindex(
        result.obs[group_column].astype(str)
    ).to_numpy(dtype=float)
    try:
        numeric_doses = pd.to_numeric(result.obs[dose_col].astype(str))
    except (ValueError, TypeError):
        pass  # Dose groups can be labeled categorically when no curve is fitted.
    else:
        result.obs[dose_col] = numeric_doses
    result.obs = result.obs.drop(columns=group_column)
    result = result[result.obs.sort_values([target_col, dose_col]).index].copy()
    result.obs_names = result.obs_names.str.replace(separator, "_", regex=False)
    result.obs_names_make_unique()
    return result


def _try_hill_fit(
    doses: np.ndarray, responses: np.ndarray
) -> dict[str, float | bool] | Exception:
    try:
        return _fit_hill(doses, responses)
    except (ValueError, RuntimeError) as error:
        return error


def fit_dose_response(
    adata: AnnData,
    response: str = "distance",
    *,
    target_col: str = "perturbation",
    dose_col: str = "dose",
    key_added: str | None = None,
    n_jobs: int | None = None,
) -> None:
    """Store per-observation Hill fitted values and per-target parameters in .obs."""
    import scanpy as sc

    data = sc.get.obs_df(adata, keys=[target_col, dose_col, response])
    doses = data[dose_col].to_numpy(dtype=float)
    responses = data[response].to_numpy(dtype=float)
    if (doses < 0).any():
        raise ValueError("Dose values must be non-negative.")

    labels = data[target_col]
    positions = labels.groupby(labels, observed=True, sort=False).indices
    fits = Parallel(n_jobs=n_jobs)(
        delayed(_try_hill_fit)(doses[rows], responses[rows])
        for rows in positions.values()
    )

    fitted = np.full(len(data), np.nan)
    records: dict[object, dict[str, float | bool]] = {}
    for (perturbation, rows), result in zip(positions.items(), fits, strict=True):
        if isinstance(result, Exception):
            warnings.warn(
                f"Cannot fit a Hill curve for perturbation {perturbation!r}: {result}",
                UserWarning,
                stacklevel=2,
            )
            fit: dict[str, float | bool] = dict.fromkeys(
                ("e0", "emax", "slope", "ec50", "ec50_se", "r_squared"), np.nan
            )
            fit["ec50_in_range"] = False
        else:
            fit = result
            fitted[rows] = _four_parameter_logistic(
                doses[rows], fit["e0"], fit["emax"], np.log(fit["ec50"]), fit["slope"]
            )
            if np.isnan(fit["ec50_se"]):
                warnings.warn(
                    f"Cannot estimate the EC50 standard error for perturbation {perturbation!r}. "
                    "Inspect the dose range and fitted curve before interpreting the estimate.",
                    UserWarning,
                    stacklevel=2,
                )
        records[perturbation] = fit

    if labels.isna().any():
        warnings.warn(
            "Cannot fit a Hill curve for observations without a target label.",
            UserWarning,
            stacklevel=2,
        )
    prefix = response if key_added is None else key_added
    fits = pd.DataFrame.from_dict(
        records,
        orient="index",
        columns=[
            "e0",
            "emax",
            "slope",
            "ec50",
            "ec50_se",
            "r_squared",
            "ec50_in_range",
        ],
    )
    adata.obs[f"{prefix}_fitted"] = fitted
    for col in fits.columns:
        values = fits[col].reindex(labels)
        if col == "ec50_in_range":
            values = values.eq(True)
        adata.obs[f"{prefix}_{col}"] = values.to_numpy()


def plot_dose_response(
    adata: AnnData,
    response: str = "distance",
    *,
    target_col: str = "perturbation",
    dose_col: str = "dose",
    key_added: str | None = None,
    perturbations: Sequence[str] | None = None,
    ncols: int = 4,
) -> Figure:
    """Draw measured responses and fitted Hill curves in ordered target panels."""
    import scanpy as sc
    from matplotlib import pyplot as plt

    prefix = response if key_added is None else key_added
    data = sc.get.obs_df(adata, keys=[target_col, dose_col, response])
    obs = adata.obs
    observed_labels = data[target_col].dropna().unique()
    labels = list(observed_labels if perturbations is None else perturbations)
    if ncols < 1 or not labels or not set(labels).issubset(observed_labels):
        raise ValueError(
            "Select at least one observed perturbation and a positive column count"
        )
    ncols = min(ncols, len(labels))
    nrows = -(-len(labels) // ncols)
    fig, axes = plt.subplots(
        nrows,
        ncols,
        figsize=(3.5 * ncols, 3 * nrows),
        squeeze=False,
        layout="constrained",
    )
    for ax, label in zip(axes.flat, labels, strict=False):
        mask = (data[target_col] == label).to_numpy()
        doses = data.loc[mask, dose_col].to_numpy(dtype=float)
        ax.scatter(doses, data.loc[mask, response], zorder=3)
        ax.set(title=str(label), xlabel=dose_col, ylabel=response)
        positive = doses[doses > 0]
        if not positive.size:
            continue
        lowest = positive.min()
        if f"{prefix}_ec50" in obs and np.isfinite(
            (fit := obs.loc[mask].iloc[0])[f"{prefix}_ec50"]
        ):
            grid = np.geomspace(lowest, doses.max(), 200)
            curve = _four_parameter_logistic(
                grid,
                fit[f"{prefix}_e0"],
                fit[f"{prefix}_emax"],
                np.log(fit[f"{prefix}_ec50"]),
                fit[f"{prefix}_slope"],
            )
            ax.plot(grid, curve, color="tab:orange")
            if fit[f"{prefix}_ec50_in_range"]:
                ax.axvline(fit[f"{prefix}_ec50"], color="0.5", linestyle=":")
        ax.set_xscale("symlog", linthresh=lowest)
        ax.set_xlim(0 if (doses == 0).any() else lowest / 2, doses.max() * 2)
    for ax in axes.flat[len(labels) :]:
        ax.set_visible(False)

    return fig
