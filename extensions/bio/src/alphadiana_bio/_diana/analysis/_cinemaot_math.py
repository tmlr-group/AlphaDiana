"""Rank dependence and matrix balancing used in CINEMA-OT."""

# Adapted from pertpy 9829c1a2 under the MIT license.
# See third_party/pertpy-LICENSE.txt.

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import scipy.stats as ss

if TYPE_CHECKING:
    from numpy.typing import ArrayLike


class Xi:
    """A fast implementation of cross-rank dependence metric used in CINEMA-OT."""

    def __init__(self, x, y, random_state: int | None = 0):
        self.x = x
        self.y = y
        self.random_state = random_state

    @property
    def sample_size(self):
        return len(self.x)

    @property
    def x_ordered_rank(self):
        # PI is the rank vector for x, with ties broken at random
        len_x = len(self.x)
        rng = np.random.default_rng(self.random_state)
        perm = rng.permutation(len_x)
        x_shuffled = self.x[perm]

        ranks = np.empty(len_x, dtype=int)
        ranks[perm[np.argsort(x_shuffled, stable=True)]] = np.arange(1, len_x + 1)

        return ranks

    @property
    def y_rank_max(self):
        # f[i] is number of j s.t. y[j] <= y[i], divided by n.
        return ss.rankdata(self.y, method="max") / self.sample_size

    @property
    def g(self):
        # g[i] is number of j s.t. y[j] >= y[i], divided by n.
        return ss.rankdata(-self.y, method="max") / self.sample_size

    @property
    def x_ordered(self):
        # order of the x's, ties broken at random.
        return np.argsort(self.x_ordered_rank)

    @property
    def x_rank_max_ordered(self):
        return self.y_rank_max[self.x_ordered]

    @property
    def mean_absolute(self):
        x1 = self.x_rank_max_ordered[0 : (self.sample_size - 1)]
        x2 = self.x_rank_max_ordered[1 : self.sample_size]

        return (
            np.mean(np.abs(x1 - x2)) * (self.sample_size - 1) / (2 * self.sample_size)
        )

    @property
    def inverse_g_mean(self):
        gvalue = self.g
        return np.mean(gvalue * (1 - gvalue))

    @property
    def correlation(self):
        """Xi correlation."""
        return 1 - self.mean_absolute / self.inverse_g_mean

    @classmethod
    def xi(cls, x, y):
        return cls(x, y)

    def pval_asymptotic(self, ties: bool = False):
        """Returns p values of the correlation.

        Args:
            ties: boolean
                If ties is true, the algorithm assumes that the data has ties
                and employs the more elaborated theory for calculating
                the P-value. Otherwise, it uses the simpler theory. There is
                no harm in setting tiles True, even if there are no ties.

        Returns:
            p value
        """
        # If there are no ties, return xi and theoretical P-value:
        if ties:
            return 1 - ss.norm.cdf(
                np.sqrt(self.sample_size) * self.correlation / np.sqrt(2 / 5)
            )

        # If there are ties, and the theoretical method is to be used for calculation P-values:
        # The following steps calculate the theoretical variance in the presence of ties:
        sorted_ordered_x_rank = sorted(self.x_rank_max_ordered)

        ind = [i + 1 for i in range(self.sample_size)]
        ind2 = [2 * self.sample_size - 2 * ind[i - 1] + 1 for i in ind]

        a = (
            np.mean(
                [i * j * j for i, j in zip(ind2, sorted_ordered_x_rank, strict=False)]
            )
            / self.sample_size
        )

        c = (
            np.mean([i * j for i, j in zip(ind2, sorted_ordered_x_rank, strict=False)])
            / self.sample_size
        )

        cq = np.cumsum(sorted_ordered_x_rank)

        m = [
            (i + (self.sample_size - j) * k) / self.sample_size
            for i, j, k in zip(cq, ind, sorted_ordered_x_rank, strict=False)
        ]

        b = np.mean([np.square(i) for i in m])
        v = (a - 2 * b + np.square(c)) / np.square(self.inverse_g_mean)

        return 1 - ss.norm.cdf(
            np.sqrt(self.sample_size) * self.correlation / np.sqrt(v)
        )


class SinkhornKnopp:
    """An simple implementation of Sinkhorn iteration used in the biwhitening approach."""

    def __init__(
        self,
        max_iter: float = 1000,
        setr: int = 0,
        setc: float = 0,
        epsilon: float = 1e-3,
    ):
        if max_iter < 0:
            raise ValueError(f"max_iter is {max_iter} but must be greater than 0.")
        self._max_iter = int(max_iter)

        if not epsilon > 0 and epsilon < 1:
            raise ValueError(
                f"epsilon is {epsilon} but must be between 0 and 1 exclusive."
            )
        self._epsilon = epsilon
        self._setr = setr
        self._setc = setc
        self._stopping_condition: str | None = None
        self._iterations = 0
        self._D1 = np.ones(1)
        self._D2 = np.ones(1)

    def fit(self, P: ArrayLike):
        """Fit the diagonal matrices in Sinkhorn Knopp's algorithm.

        Args:
            P: 2d array-like
               Must be a square non-negative 2d array-like object, that
               is convertible to a numpy array. The matrix must not be
               equal to 0 and it must have total support for the algorithm to converge.

        Returns:
            A double stochastic matrix.
        """
        P = np.asarray(P)
        assert np.all(P >= 0)
        assert P.ndim == 2

        N = P.shape[0]
        rsum = P.shape[1] if np.sum(abs(self._setr)) == 0 else self._setr
        csum = P.shape[0] if np.sum(abs(self._setc)) == 0 else self._setc
        max_threshr = rsum + self._epsilon
        min_threshr = rsum - self._epsilon
        max_threshc = csum + self._epsilon
        min_threshc = csum - self._epsilon
        # Initialize r and c, the diagonals of D1 and D2
        # and warn if the matrix does not have support.
        r = np.ones((N, 1))
        pdotr = P.T.dot(r)

        c = 1 / pdotr
        pdotc = P.dot(c)

        r = 1 / pdotc
        del pdotr, pdotc

        P_eps = np.copy(P)
        while (
            np.any((row_sums := np.sum(P_eps, axis=1)) < min_threshr)
            or np.any(row_sums > max_threshr)
            or np.any((col_sums := np.sum(P_eps, axis=0)) < min_threshc)
            or np.any(col_sums > max_threshc)
        ):
            c = csum / P.T.dot(r)
            r = rsum / P.dot(c)

            P_eps = r * P * c.T

            self._iterations += 1

            if self._iterations >= self._max_iter:
                self._stopping_condition = "max_iter"
                break

        if not self._stopping_condition:
            self._stopping_condition = "epsilon"

        self._D1 = np.squeeze(r)
        self._D2 = np.squeeze(c)
        P_eps = self._D1[:, None] * P * self._D2[None, :]

        return P_eps
