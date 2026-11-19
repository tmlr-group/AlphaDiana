"""NumPyro model and initialization for tascCODA."""

import jax.numpy as jnp
import numpy as np
import numpyro as npy
import numpyro.distributions as npd

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def tasccoda_model(counts, covariates, n_total, ref_index, sample_adata):
    """Fit the tree-aggregated Dirichlet-multinomial model."""
    # data dimensions
    N, D = sample_adata.obsm["covariate_matrix"].shape
    P = sample_adata.n_vars
    T = sample_adata.uns["scCODA_params"]["T"]

    # spike-and-slab LASSO parameters
    lambda_0 = sample_adata.uns["scCODA_params"]["sslasso_pen_args"]["lambda_0"]
    lambda_1 = sample_adata.uns["scCODA_params"]["sslasso_pen_args"]["lambda_1_scaled"]

    # Reference nodes must be sorted by index
    ref_nodes = jnp.sort(ref_index)
    num_ref_nodes = len(ref_nodes)

    # numpyro plates for all dimensions
    covariate_axis = npy.plate("covs", D, dim=-2)
    node_axis = npy.plate("ct", T, dim=-1)
    node_axis_nobl = npy.plate("ctnb", T - num_ref_nodes, dim=-1)
    cell_type_axis = npy.plate("ct", P, dim=-1)
    sample_axis = npy.plate("sample", N, dim=-2)

    # The mixing weight is held fixed because its posterior collapses toward zero.
    theta = npy.deterministic(
        "theta",
        jnp.array(sample_adata.uns["scCODA_params"]["sslasso_pen_args"]["theta"]),
    )

    with covariate_axis, node_axis_nobl:
        a_0 = npy.sample("a_0", npd.Exponential((lambda_0**2) / 2))
        b_raw_0 = npy.sample("b_raw_0", npd.Normal(0.0, 1.0))
        b_tilde_0 = npy.deterministic("b_tilde_0", a_0 * b_raw_0)

        a_1 = npy.sample("a_1", npd.Exponential((lambda_1**2) / 2))
        b_raw_1 = npy.sample("b_raw_1", npd.Normal(0.0, 1.0))
        b_tilde_1 = npy.deterministic("b_tilde_1", a_1 * b_raw_1)

        # calculate proposed beta and perform spike-and-slab
        b_tilde = (1 - theta) * b_tilde_0 + theta * b_tilde_1

    with node_axis, covariate_axis:
        # Include effect 0 for reference nodes
        ref_inserts = jnp.array([ref_nodes[i] - i for i in range(num_ref_nodes)])
        b_tilde = jnp.insert(b_tilde, ref_inserts, jnp.zeros(shape=[D, 1]), axis=-1)
        b_tilde = npy.deterministic("b_tilde", b_tilde)

    with cell_type_axis:
        # Intercepts
        alpha = npy.sample("alpha", npd.Normal(0.0, 10.0))

        with covariate_axis:
            # sum up tree levels
            beta = npy.deterministic(
                "beta",
                jnp.matmul(
                    b_tilde, sample_adata.uns["scCODA_params"]["ancestor_matrix"].T
                ),
            )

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


def tasccoda_initial_values(data, seed):
    params = data.uns["scCODA_params"]
    penalties = params["sslasso_pen_args"]
    size = (
        data.obsm["covariate_matrix"].shape[1],
        params["T"] - len(params["reference_index"]),
    )
    rng = np.random.default_rng(seed)
    return {
        "a_0": np.ones(size) * 1 / penalties["lambda_0"],
        "b_raw_0": rng.normal(0.0, 1.0, size),
        "a_1": np.ones(size) * 1 / penalties["lambda_1_scaled"],
        "b_raw_1": rng.normal(0.0, 1.0, size),
        "alpha": rng.normal(0.0, 1.0, data.n_vars),
    }
