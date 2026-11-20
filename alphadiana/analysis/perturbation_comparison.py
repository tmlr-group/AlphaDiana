"""Compare fixed observed and estimated cell profiles."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from scipy import sparse

if TYPE_CHECKING:
    from sklearn.base import ClassifierMixin

CellMatrix = np.ndarray | sparse.spmatrix | sparse.sparray


# Comparison statistics follow pertpy 9829c1a2 (MIT).
def compare_perturbation_classification(
    real: CellMatrix,
    simulated: CellMatrix,
    control: CellMatrix,
    *,
    classifier: ClassifierMixin | None = None,
) -> float:
    """Normalize simulated positive accuracy by real positive accuracy, capped at one."""
    from sklearn.linear_model import LogisticRegression

    if real.shape[1] != simulated.shape[1] or control.shape[1] != real.shape[1]:
        raise ValueError(
            "Real, simulated and control profiles must use the same features"
        )
    if classifier is None:
        classifier = LogisticRegression()
    profiles = (real, control)
    if any(sparse.issparse(matrix) for matrix in profiles):
        fitted_profiles = sparse.vstack(
            [sparse.csr_matrix(matrix) for matrix in profiles], format="csr"
        )
    else:
        fitted_profiles = np.vstack(profiles)
    labels = np.concatenate(
        (np.full(real.shape[0], "comp"), np.full(control.shape[0], "ctrl"))
    )
    classifier.fit(fitted_profiles, labels)
    baseline = classifier.score(real, labels[: real.shape[0]])
    if baseline == 0:
        raise ValueError("Real perturbation classification accuracy is zero")
    return float(
        min(
            1.0,
            classifier.score(simulated, np.full(simulated.shape[0], "comp")) / baseline,
        )
    )


def compare_perturbation_neighbors(
    real: CellMatrix,
    simulated: CellMatrix,
    *,
    control: CellMatrix | None = None,
    use_simulated_for_knn: bool = False,
    n_neighbors: int = 20,
    random_state: int = 0,
    n_jobs: int = 1,
) -> dict[str, float]:
    """Return indexed label proportions among neighbors of the simulated profiles."""
    from pynndescent import NNDescent

    if real.shape[1] != simulated.shape[1] or (
        control is not None and control.shape[1] != real.shape[1]
    ):
        raise ValueError(
            "Real, simulated and control profiles must use the same features"
        )
    if (
        not real.shape[0]
        or not simulated.shape[0]
        or (control is not None and not control.shape[0])
    ):
        raise ValueError("Every supplied profile group must contain cells")
    include_simulated = control is None or use_simulated_for_knn
    matrices = [real]
    if include_simulated:
        matrices.insert(0, simulated)
    if control is not None:
        matrices.append(control)
    if any(sparse.issparse(item) for item in (*matrices, simulated)):
        matrix = sparse.vstack(
            [sparse.csr_matrix(item) for item in matrices], format="csr"
        )
        # NNDescent sorts sparse query indices in place.
        simulated = sparse.csr_matrix(simulated, copy=True)
    else:
        matrix = np.vstack(matrices)
    if not 1 <= n_neighbors <= matrix.shape[0]:
        raise ValueError("n_neighbors must be within the number of indexed profiles")
    labels = np.full(matrix.shape[0], "comp")
    proportions = {"comp": 0.0}
    if include_simulated:
        labels[: simulated.shape[0]] = "siml"
        proportions["siml"] = 0.0
    if control is not None:
        labels[-control.shape[0] :] = "ctrl"
        proportions["ctrl"] = 0.0
    index = NNDescent(
        matrix,
        n_neighbors=min(max(50, n_neighbors), matrix.shape[0]),
        random_state=random_state,
        n_jobs=n_jobs,
    )
    indices, distances = index.query(simulated, k=n_neighbors)
    if np.any(indices < 0) or not np.isfinite(distances).all():
        raise ValueError("Nearest-neighbor search returned incomplete neighborhoods")
    groups, counts = np.unique(labels[indices], return_counts=True)
    proportions.update(zip(groups, (counts / counts.sum()).tolist(), strict=True))
    return proportions
