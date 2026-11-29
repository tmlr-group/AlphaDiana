"""Constrained spherical Gaussian mixtures for Mixscape classification."""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from typing import Any

import numpy as np
from numba import njit
from sklearn.cluster import kmeans_plusplus
from sklearn.exceptions import ConvergenceWarning
from sklearn.mixture import GaussianMixture
from sklearn.mixture._gaussian_mixture import _compute_precision_cholesky
from sklearn.utils import check_random_state

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.

_LOG_2PI = math.log(2 * math.pi)
_NK_EPS = 10 * np.finfo(np.float64).eps
_EM_TOL = 1e-8
_EM_MAX_ITER = 5000


class MixscapeGaussianMixture(GaussianMixture):
    def __init__(
        self,
        n_components: int,
        fixed_means: Sequence[float | None] | None = None,
        fixed_covariances: Sequence[float | None] | None = None,
        **kwargs,
    ):
        """Custom Gaussian Mixture Model where means and covariances can be fixed for specific components.

        Args:
            n_components: Number of Gaussian components
            fixed_means: Means to fix (use None for those that should be estimated)
            fixed_covariances: Covariances to fix (use None for those that should be estimated)
            **kwargs: Additional arguments passed to scikit-learn's GaussianMixture
        """
        super().__init__(n_components=n_components, **kwargs)
        self.fixed_means = fixed_means
        self.fixed_covariances = fixed_covariances

        self.fixed_mean_indices: list[int] = []
        self.fixed_mean_values: np.ndarray | list[float] = []
        if fixed_means is not None:
            self.fixed_mean_indices = [
                i for i, m in enumerate(fixed_means) if m is not None
            ]
            if self.fixed_mean_indices:
                self.fixed_mean_values = np.array(
                    [fixed_means[i] for i in self.fixed_mean_indices]
                )

        self.fixed_cov_indices: list[int] = []
        self.fixed_cov_values: np.ndarray | list[float] = []
        if fixed_covariances is not None:
            self.fixed_cov_indices = [
                i for i, c in enumerate(fixed_covariances) if c is not None
            ]
            if self.fixed_cov_indices:
                self.fixed_cov_values = np.array(
                    [fixed_covariances[i] for i in self.fixed_cov_indices]
                )

    def _m_step(self, X: np.ndarray, log_resp: np.ndarray, xp: Any | None = None):
        """Modified M-step to respect fixed means and covariances.

        xp is the array API namespace passed by sklearn 1.6+ for backend compatibility.
        """
        super()._m_step(X, log_resp, xp=xp)

        if self.fixed_mean_indices:
            self.means_[self.fixed_mean_indices] = self.fixed_mean_values

        if self.fixed_cov_indices:
            self.covariances_[self.fixed_cov_indices] = self.fixed_cov_values
            self.precisions_cholesky_ = _compute_precision_cholesky(
                self.covariances_, self.covariance_type
            )

        return self


@njit(cache=True)
def _kmeans_assign_1d(x: np.ndarray, centers: np.ndarray, labels: np.ndarray) -> None:
    sq_centers = centers * centers
    for i in range(x.size):
        label = 0
        best = sq_centers[0] - 2.0 * (x[i] * centers[0])
        for j in range(1, centers.size):
            dist = sq_centers[j] - 2.0 * (x[i] * centers[j])
            if dist < best:
                best = dist
                label = j
        labels[i] = label


@njit(cache=True)
def _kmeans_1d(
    x: np.ndarray, centers: np.ndarray, tol: float, max_iter: int = 300
) -> np.ndarray:
    """Labels of :class:`~sklearn.cluster.KMeans`' Lloyd iterations on 1-D data starting from `centers`."""
    labels = np.full(x.size, -1, dtype=np.int64)
    labels_old = labels.copy()
    for _ in range(max_iter):
        _kmeans_assign_1d(x, centers, labels)
        sums = np.zeros_like(centers)
        counts = np.zeros_like(centers)
        for i in range(x.size):
            sums[labels[i]] += x[i]
            counts[labels[i]] += 1.0
        for j in range(centers.size):
            if counts[j] == 0:
                far = np.argmax((x - centers[labels]) ** 2)
                sums[labels[far]] -= x[far]
                counts[labels[far]] -= 1.0
                sums[j] = x[far]
                counts[j] = 1.0
        new_centers = sums * (1.0 / counts)
        shift = np.sum((new_centers - centers) ** 2)
        centers = new_centers
        if (labels == labels_old).all():
            return labels
        if shift <= tol:
            break
        labels_old[:] = labels
    _kmeans_assign_1d(x, centers, labels)
    return labels


@njit(cache=True)
def _gmm_e_step(x: np.ndarray, params: np.ndarray, log_resp: np.ndarray) -> float:
    """Fill `log_resp` for a two-component 1-D Gaussian mixture and return the summed log-likelihood.

    `params` holds the weights, means and precision Cholesky factors as rows.
    """
    weights, means, prec_chol = params[0], params[1], params[2]
    prec = prec_chol * prec_chol
    log_prec_chol = np.log(prec_chol)
    log_weights = np.log(weights)
    log_likelihood = 0.0
    for i in range(x.size):
        for j in range(2):
            log_prob = (
                means[j] * means[j] * prec[j]
                - 2 * (x[i] * means[j] * prec[j])
                + x[i] * x[i] * prec[j]
            )
            log_resp[i, j] = (
                -0.5 * (_LOG_2PI + log_prob) + log_prec_chol[j] + log_weights[j]
            )
        hi = max(log_resp[i, 0], log_resp[i, 1])
        lo = min(log_resp[i, 0], log_resp[i, 1])
        log_norm = (np.log(2.0) if lo == hi else np.log1p(np.exp(lo - hi))) + hi
        log_resp[i, 0] -= log_norm
        log_resp[i, 1] -= log_norm
        log_likelihood += log_norm
    return log_likelihood


@njit(cache=True)
def _gmm_em(
    x: np.ndarray, params: np.ndarray, tol: float, max_iter: int, reg_covar: float
) -> tuple[np.ndarray, bool]:
    """EM of a spherical two-component :class:`~sklearn.mixture.GaussianMixture` on 1-D data with the first mean and variance fixed."""
    params = params.copy()
    log_resp = np.empty((x.size, 2))
    lower_bound = -np.inf
    for _ in range(max_iter):
        prev_lower_bound = lower_bound
        lower_bound = _gmm_e_step(x, params, log_resp) / x.size
        nk = np.zeros(2)
        sum_x = np.zeros(2)
        sum_x2 = np.zeros(2)
        for i in range(x.size):
            for j in range(2):
                resp = np.exp(log_resp[i, j])
                nk[j] += resp
                sum_x[j] += resp * x[i]
                sum_x2[j] += resp * (x[i] * x[i])
        nk += _NK_EPS
        means = sum_x / nk
        covariances = sum_x2 / nk - means**2 + reg_covar
        if (covariances <= 0.0).any():
            raise ValueError(
                "Fitting the mixture model failed because a component has an ill-defined covariance."
            )
        params[0] = nk / nk.sum()
        params[1, 1] = means[1]
        params[2, 1] = 1.0 / np.sqrt(covariances[1])
        if abs(lower_bound - prev_lower_bound) < tol:
            return params, True
    return params, False


def _mixscape_gmm_fit(
    x: np.ndarray,
    *,
    means_init: np.ndarray,
    precisions_init: np.ndarray,
    random_state: int | np.random.RandomState | None,
    tol: float = _EM_TOL,
    max_iter: int = _EM_MAX_ITER,
    reg_covar: float = 1e-6,
) -> tuple[np.ndarray, np.ndarray]:
    """Component means and standard deviations of :class:`MixscapeGaussianMixture` fitted to `x` with the first mean and variance fixed.

    Reproduces scikit-learn's k-means initialisation, EM updates and convergence check for two spherical components.
    """
    rng = check_random_state(random_state)
    x_centered = x - x.mean()
    centers, _ = kmeans_plusplus(x_centered.reshape(-1, 1), 2, random_state=rng)
    labels = _kmeans_1d(x_centered, centers[:, 0], np.var(x) * 1e-4)
    weights = (np.bincount(labels, minlength=2) + _NK_EPS) / x.size
    params, converged = _gmm_em(
        x,
        np.stack([weights, means_init, np.sqrt(precisions_init)]),
        tol,
        max_iter,
        reg_covar,
    )
    if not converged:
        warnings.warn(
            "Best performing initialization did not converge. "
            "Try different init parameters, or increase max_iter, tol, or check for degenerate data.",
            ConvergenceWarning,
            stacklevel=3,
        )
    return params[1], 1.0 / params[2]
