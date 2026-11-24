"""NumPyro samplers and persisted posterior diagnostics for scCODA."""

from __future__ import annotations

import warnings

import jax
import jax.numpy as jnp
import numpy as np
import numpyro as npy
import numpyro.distributions as npd
from numpyro.infer import HMC, MCMC, NUTS, Predictive, initialization

from alphadiana.analysis.cell_type_composition import _check_composition_axes

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def sccoda_model(counts, covariates, n_total, ref_index, sample_adata):
    """Apply a spike-and-slab prior to a Dirichlet-multinomial composition model."""
    N, D = sample_adata.obsm["covariate_matrix"].shape
    P = sample_adata.n_vars

    # numpyro plates for all dimensions
    covariate_axis = npy.plate("covs", D, dim=-2)
    cell_type_axis = npy.plate("ct", P, dim=-1)
    cell_type_axis_nobl = npy.plate("ctnb", P - 1, dim=-1)
    sample_axis = npy.plate("sample", N, dim=-2)

    # Effect priors
    with covariate_axis:
        sigma_d = npy.sample("sigma_d", npd.HalfCauchy(1.0))

    with covariate_axis, cell_type_axis_nobl:
        b_offset = npy.sample("b_offset", npd.Normal(0.0, 1.0))

        # spike-and-slab
        ind_raw = npy.sample("ind_raw", npd.Normal(0.0, 1.0))
        ind_scaled = ind_raw * 50
        ind = npy.deterministic("ind", jnp.exp(ind_scaled) / (1 + jnp.exp(ind_scaled)))

        b_raw = sigma_d * b_offset

        beta_raw = npy.deterministic("b_raw", ind * b_raw)

    with cell_type_axis:
        # Intercepts
        alpha = npy.sample("alpha", npd.Normal(0.0, 5.0))

        # Add 0 effect reference feature
        with covariate_axis:
            beta_full = jnp.concatenate(
                (
                    beta_raw[:, :ref_index],
                    jnp.zeros(shape=[D, 1]),
                    beta_raw[:, ref_index:],
                ),
                axis=-1,
            )
            beta = npy.deterministic("beta", beta_full)

    # Combine intercepts and effects
    with sample_axis:
        concentrations = npy.deterministic(
            "concentrations",
            jnp.nan_to_num(jnp.exp(alpha + jnp.matmul(covariates, beta))),
        )

    # Calculate DM-distributed counts
    predictions = npy.sample(
        "counts",
        npd.DirichletMultinomial(concentrations, n_total, validate_args=False),
        obs=counts,
    )

    return predictions


def sccoda_initial_values(sample_adata, seed):
    covariates = sample_adata.obsm["covariate_matrix"].shape[1]
    cell_types = sample_adata.n_vars
    rng = np.random.default_rng(seed)
    return {
        "sigma_d": np.ones((covariates, 1)),
        "b_offset": rng.normal(0, 1, (covariates, cell_types - 1)),
        "ind_raw": np.zeros((covariates, cell_types - 1)),
        "alpha": rng.normal(0, 1, cell_types),
    }


def _model_inputs(data, *, predictive=False):
    totals = jnp.array(data.obsm["sample_counts"], dtype=jnp.float64)
    return {
        "counts": jnp.array(data.X, dtype=jnp.float64),
        "covariates": jnp.array(data.obsm["covariate_matrix"], dtype=jnp.float64),
        "n_total": jnp.rint(totals) if predictive else totals,
        "ref_index": jnp.array(data.uns["scCODA_params"]["reference_index"]),
        "sample_adata": data,
    }


def fit_composition(
    prepared,
    model,
    initial_values,
    *,
    model_type,
    algorithm,
    num_samples,
    num_warmup,
    seed,
    progress_bar,
    kernel_options,
):
    """Validate a prepared model and return a copy with the sampler results."""
    if algorithm not in ("NUTS", "HMC"):
        raise ValueError(f"Unknown composition sampler: {algorithm!r}")
    if num_samples is None:
        num_samples = 10000 if algorithm == "NUTS" else 20000
    if num_warmup is None:
        num_warmup = 1000 if algorithm == "NUTS" else 5000
    if num_samples < 1 or num_warmup < 0:
        raise ValueError(
            "num_samples must be positive and num_warmup must be nonnegative"
        )
    if seed is None:
        seed = (
            0
            if algorithm == "NUTS"
            else int(np.random.default_rng().integers(0, 10000))
        )
    params = prepared.uns.get("scCODA_params", {})
    if params.get("model_type") != model_type:
        raise ValueError(f"Expected composition prepared for the {model_type} model")
    _check_composition_axes(prepared)
    data = prepared.copy()
    sample_composition(
        data,
        model,
        initial_values,
        algorithm=algorithm,
        seed=seed,
        num_samples=num_samples,
        num_warmup=num_warmup,
        progress_bar=progress_bar,
        kernel_options=kernel_options,
    )
    return data


def sample_composition(
    data,
    model,
    initial_values,
    *,
    algorithm,
    seed,
    num_samples,
    num_warmup,
    progress_bar,
    kernel_options,
):
    """Run the original sampler and save all arrays required to reconstruct diagnostics."""
    kernel_type = {"NUTS": NUTS, "HMC": HMC}[algorithm]
    with jax.enable_x64():
        key = jax.random.key_data(jax.random.key(seed))
        init = initial_values(data, seed)
        options = dict(kernel_options)
        options.setdefault("init_strategy", initialization.init_to_value(values=init))
        chain = MCMC(
            kernel_type(model, **options),
            num_warmup=num_warmup,
            num_samples=num_samples,
            progress_bar=progress_bar,
        )
        chain.run(
            key,
            **_model_inputs(data),
            extra_fields=(
                "potential_energy",
                "num_steps",
                "adapt_state.step_size",
                "accept_prob",
                "mean_accept_prob",
            ),
        )
        rate = np.asarray(chain.last_state.mean_accept_prob)
        if rate < 0.6 or rate > 0.95:
            warnings.warn(
                f"Unusual {algorithm} acceptance rate ({float(rate):.3f}).",
                RuntimeWarning,
                stacklevel=3,
            )
        data.uns["scCODA_params"]["mcmc"] = {
            "rng_key": np.array(key),
            "init_params": init,
            "num_samples": num_samples,
            "num_warmup": num_warmup,
            "algorithm": algorithm,
            "acceptance_rate": rate,
            "samples": {
                name: np.array(values) for name, values in chain.get_samples().items()
            },
            "num_chains": int(chain.num_chains),
            "extra_fields": {
                name.replace(".", "_"): np.asarray(values)
                for name, values in chain.get_extra_fields().items()
            },
        }


def composition_arviz(
    data, model, *, dims, coords, seed, num_prior_samples, posterior_predictive
):
    """Reconstruct posterior archives from saved samples, including optional predictive draws."""
    import arviz as az

    state = data.uns["scCODA_params"]["mcmc"]
    if "samples" not in state:
        raise ValueError(
            "Run composition sampling before building posterior diagnostics"
        )
    samples = {name: np.asarray(values) for name, values in state["samples"].items()}
    chains = int(state.get("num_chains", 1)) or 1

    def group(draws, num_chains, *, predictive=False):
        grouped = {}
        for name, values in draws.items():
            array = np.asarray(values)
            if predictive and (
                name == "counts" or array.ndim - 1 != len(dims.get(name, ()))
            ):
                continue
            grouped[name] = array.reshape((num_chains, -1, *array.shape[1:]))
        return grouped

    result = {"posterior": group(samples, chains)}
    if state.get("extra_fields"):
        result["sample_stats"] = group(state["extra_fields"], chains)
    if num_prior_samples > 0 or posterior_predictive:
        if seed is None:
            seed = int(np.random.default_rng().integers(0, 10000))
        with jax.enable_x64():
            key = jax.random.key(seed)
            inputs = _model_inputs(data, predictive=True)
            if num_prior_samples > 0:
                draws = Predictive(model, num_samples=num_prior_samples)(key, **inputs)
                result["prior"] = group(draws, 1, predictive=True)
            if posterior_predictive:
                draws = Predictive(model, samples)(key, **inputs)
                result["posterior_predictive"] = group(draws, chains, predictive=True)
    return az.from_dict(result, coords=coords, dims=dims)
