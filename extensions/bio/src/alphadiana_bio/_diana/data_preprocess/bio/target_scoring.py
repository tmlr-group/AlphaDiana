"""Frozen TRAIN-only linear mapping from STATE expression to one target phenotype."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any


def mean_by_label(adata: Any, labels: Any) -> dict[str, Any]:
    import numpy as np

    return {
        label: np.asarray(
            adata.X[np.flatnonzero(labels == label)].mean(axis=0)
        ).reshape(-1)
        for label in np.unique(labels)
    }


def fit_train_mapping(
    released_prediction: Path,
    benchmark: Any,
    *,
    phenotype: str,
    split_column: str,
    control: str,
    alphas: Sequence[float],
) -> tuple[Any, tuple[str, ...], float]:
    """Fit the existing StandardScaler/RidgeCV recipe using only TRAIN targets."""
    import anndata as ad
    import numpy as np
    import pandas as pd
    from sklearn.linear_model import RidgeCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    train = benchmark.loc[
        (benchmark["pheno"] == phenotype) & (benchmark[split_column] == "train")
    ].copy()
    if train["pert"].duplicated().any():
        raise ValueError("training target rows must have unique candidate IDs")
    released = ad.read_h5ad(released_prediction, backed="r")
    try:
        labels = released.obs["gene"].astype(str).to_numpy()
        # Exclude validation/test populations from feature preparation as well as fitting.
        selected = set(train["pert"].astype(str)) | {control}
        positions = np.flatnonzero(np.isin(labels, tuple(selected)))
        training_matrix = released[positions].to_memory()
        means = mean_by_label(training_matrix, labels[positions])
    finally:
        released.file.close()
    if control not in means:
        raise ValueError("training matrix has no control population")
    train = train[train["pert"].astype(str).isin(means)]
    if len(train) < 3:
        raise ValueError("target mapping requires at least three training candidates")
    ids = tuple(train["pert"].astype(str))
    x = np.stack([means[gene] - means[control] for gene in ids])
    y = train["mean_diff"].to_numpy(float)
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("training features and targets must be finite")
    features = pd.DataFrame(x, columns=training_matrix.var_names)
    model = make_pipeline(StandardScaler(), RidgeCV(alphas=list(alphas))).fit(
        features, y
    )
    return model, ids, float(model.score(features, y))


def require_training_axis(trained: Sequence[Any], gene_axis: Sequence[str]) -> None:
    """Accept a training axis named by ``gene_axis`` or positionally in its order.

    Published STATE releases write positional H5AD columns ("0", "1", ...);
    the bound model's ordered gene axis names them.
    """
    trained = [str(name) for name in trained]
    gene_axis = [str(name) for name in gene_axis]
    positions = [str(index) for index in range(len(gene_axis))]
    if trained != gene_axis and trained != positions:
        raise ValueError("mapping gene axis does not match the training gene axis")


def freeze_mapping(
    model: Any, *, feature_ids: Sequence[str], phenotype: str, train_ids: Sequence[str]
) -> dict[str, Any]:
    """Export numeric coefficients instead of loading executable estimator pickles."""
    scaler, ridge = model.steps[0][1], model.steps[1][1]
    feature_ids = [str(name) for name in feature_ids]
    require_training_axis(model.feature_names_in_, feature_ids)
    coefficient = ridge.coef_ / scaler.scale_
    if len(coefficient) != len(feature_ids):
        raise ValueError("mapping feature axis size mismatch")
    return {
        "schema_version": 1,
        "method": "standard-scaled-ridgecv-train-only-v1",
        "phenotype": phenotype,
        "feature_ids": list(feature_ids),
        "coefficients": coefficient.tolist(),
        "intercept": float(ridge.intercept_ - scaler.mean_ @ coefficient),
        "selected_alpha": float(ridge.alpha_),
        "train_candidate_ids": list(train_ids),
    }


def score_arrays(
    candidate_means: Any, control_mean: Any, mapping: dict[str, Any]
) -> Any:
    """Apply the canonical frozen linear readout to already aligned mean arrays."""
    import numpy as np

    coefficients = np.asarray(mapping["coefficients"], dtype=float)
    means = np.asarray(candidate_means, dtype=float)
    control = np.asarray(control_mean, dtype=float)
    size = len(mapping["feature_ids"])
    if (
        coefficients.shape != (size,)
        or means.ndim != 2
        or means.shape[1] != size
        or control.shape != (size,)
        or not np.isfinite(coefficients).all()
        or not np.isfinite(means).all()
        or not np.isfinite(control).all()
        or not np.isfinite(mapping["intercept"])
    ):
        raise ValueError("invalid frozen target coefficients or prediction arrays")
    scores = (means - control) @ coefficients + mapping["intercept"]
    if not np.isfinite(scores).all():
        raise ValueError("target scores must be finite")
    return scores


def score_matrix(
    path: Path, mapping: dict[str, Any], candidate_ids: Sequence[str], *, control: str
) -> dict[str, float]:
    import anndata as ad
    import numpy as np

    matrix = ad.read_h5ad(path, backed="r")
    try:
        if matrix.var_names.tolist() != mapping["feature_ids"]:
            raise ValueError(
                "prediction gene axis does not match the frozen target mapping"
            )
        means = mean_by_label(matrix, matrix.obs["gene"].astype(str).to_numpy())
    finally:
        matrix.file.close()
    if len(candidate_ids) == 0:
        coefficients = np.asarray(mapping["coefficients"], dtype=float)
        if (
            coefficients.shape != (len(mapping["feature_ids"]),)
            or not np.isfinite(coefficients).all()
        ):
            raise ValueError("invalid frozen target coefficients")
        return {}
    scores = score_arrays(
        np.stack([means[gene] for gene in candidate_ids]), means[control], mapping
    )
    return {
        gene: float(score) for gene, score in zip(candidate_ids, scores, strict=True)
    }
