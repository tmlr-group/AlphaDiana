"""Estimator primitives for Augur's repeated subsample validation.

Adapted from pertpy 9829c1a2 under the MIT license.
See third_party/pertpy-LICENSE.txt.
"""

from __future__ import annotations

import numpy as np
from scipy import sparse
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils import check_random_state


def _sklearn_random_state(
    random_state: int | np.random.Generator | np.random.RandomState | None,
) -> int | np.random.RandomState | None:
    if isinstance(random_state, np.random.Generator):
        return int(random_state.integers(np.iinfo(np.int32).max))
    return random_state


def _is_raw_counts(matrix) -> bool:
    sample = matrix[:1000, :1000] if matrix.shape[0] > 1000 else matrix
    values = sample.data if sparse.issparse(sample) else sample.ravel()
    return not np.any(values > 0) or bool(
        np.all(values >= 0) and np.all(values == np.round(values))
    )


def _fit_forest(
    forest: RandomForestClassifier, X: np.ndarray, y: np.ndarray
) -> list[DecisionTreeClassifier]:
    """Fit the trees of ``forest`` on float32 ``X`` one by one, bit for bit as ``RandomForestClassifier.fit`` does but without its per-tree cloning and validation."""
    random_state = check_random_state(forest.random_state)
    params = {
        name: getattr(forest, name)
        for name in forest.estimator_params
        if name != "random_state"
    }
    n_samples = X.shape[0]
    trees = []
    for _ in range(forest.n_estimators):
        seed = random_state.randint(np.iinfo(np.int32).max)
        indices = np.random.RandomState(seed).randint(
            0, n_samples, n_samples, dtype=np.int32
        )
        tree = DecisionTreeClassifier(random_state=seed, **params)
        tree.fit(
            X,
            y,
            sample_weight=np.bincount(indices, minlength=n_samples).astype(np.float64),
            check_input=False,
        )
        trees.append(tree)
    return trees


def _forest_proba(trees: list[DecisionTreeClassifier], X: np.ndarray) -> np.ndarray:
    """Class probabilities of a forest on float32 ``X``, accumulated like ``RandomForestClassifier.predict_proba``."""
    proba = np.zeros((X.shape[0], trees[0].n_classes_))
    for tree in trees:
        proba += tree.predict_proba(X, check_input=False)
    return proba / len(trees)


def _forest_importances(trees: list[DecisionTreeClassifier]) -> np.ndarray:
    """Impurity importances of a forest, like ``RandomForestClassifier.feature_importances_``."""
    importances = [
        tree.feature_importances_ for tree in trees if tree.tree_.node_count > 1
    ]
    if not importances:
        return np.zeros(trees[0].n_features_in_)
    mean = np.mean(importances, axis=0)
    return mean / np.sum(mean)
