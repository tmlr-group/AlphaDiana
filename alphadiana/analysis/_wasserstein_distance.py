"""OTT-JAX regularized transport cost between observed cell groups."""

from functools import cache

import numpy as np

# Geometry setup adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def _sqeuclidean_std(X: np.ndarray, Y: np.ndarray) -> float:
    """Standard deviation of the squared euclidean distances between all rows of `X` and `Y`, without forming them."""
    x_sq, y_sq = (X**2).sum(axis=1), (Y**2).sum(axis=1)
    x_mean, y_mean = X.mean(axis=0), Y.mean(axis=0)
    mean = x_sq.mean() + y_sq.mean() - 2 * x_mean @ y_mean
    width = max(1, 2**22 // max(X.shape[1], 1))
    gram_product = sum(
        np.sum(
            (X[:, start : start + width].T @ X) * (Y[:, start : start + width].T @ Y)
        )
        for start in range(0, X.shape[1], width)
    )
    mean_sq = (
        (x_sq**2).mean()
        + (y_sq**2).mean()
        + 2 * x_sq.mean() * y_sq.mean()
        + 4 * gram_product / (len(X) * len(Y))
        - 4 * (x_sq @ X / len(X)) @ y_mean
        - 4 * x_mean @ (y_sq @ Y / len(Y))
    )
    return float(np.sqrt(max(mean_sq - mean**2, 0.0)))


def _padded_uniform_weights(n: int) -> np.ndarray:
    """Uniform weights of `n` points, zero-padded to a multiple of a quarter of the largest power of two up to `n`."""
    step = 1 << max(n.bit_length() - 3, 0)
    weights = np.zeros(-(-n // step) * step)
    weights[:n] = 1 / n
    return weights


@cache
def _sinkhorn_solver():
    try:
        import jax
        from ott.solvers.linear.sinkhorn import Sinkhorn
    except ModuleNotFoundError as error:
        if error.name not in {"jax", "jaxlib", "ott"}:
            raise
        raise ModuleNotFoundError(
            "Wasserstein distance requires alphadiana[bio-optimal-transport]",
            name=error.name,
        ) from error
    return jax.jit(Sinkhorn())


def wasserstein_distance(left: np.ndarray, right: np.ndarray, **options) -> float:
    """Compute the regularized cost using pertpy's point-cloud geometry."""
    solver = _sinkhorn_solver()
    import jax.numpy as jnp
    from ott.geometry.pointcloud import PointCloud
    from ott.problems.linear.linear_problem import LinearProblem

    left, right = (
        np.asarray(left, dtype=np.float64),
        np.asarray(right, dtype=np.float64),
    )
    epsilon = 0.05 * _sqeuclidean_std(left, right)
    left_weights = _padded_uniform_weights(len(left))
    right_weights = _padded_uniform_weights(len(right))
    left = np.pad(left, ((0, len(left_weights) - len(left)), (0, 0)))
    right = np.pad(right, ((0, len(right_weights) - len(right)), (0, 0)))
    geometry = PointCloud(jnp.asarray(left), jnp.asarray(right), epsilon=epsilon)
    result = solver(
        LinearProblem(
            geometry, a=jnp.asarray(left_weights), b=jnp.asarray(right_weights)
        ),
        **options,
    )
    cost = float(result.reg_ot_cost)
    return cost if np.isfinite(cost) else 1.0
