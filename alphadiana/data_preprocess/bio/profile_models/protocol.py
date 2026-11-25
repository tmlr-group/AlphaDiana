"""Protocol and reference dummy predictor for Bio expression-profile models."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import numpy as np

from .spec import ProfileModelSpec


@dataclass(frozen=True)
class TrainOnlyProfileData:
    """Train-split + control single-cell and pseudobulk data with content digest.

    Never contains validation, test, or combinatorial perturbation cells.
    """

    dataset_id: str
    unit_id: str
    split_manifest_digest: str
    control_token: str
    eval_gene_names: tuple[str, ...]
    gene_axis_digest: str
    train_perturbation_ids: tuple[str, ...]
    ctrl_cells: np.ndarray
    ctrl_mean: np.ndarray
    train_cells: np.ndarray
    train_cell_perturbations: tuple[str, ...]
    train_profiles: Mapping[str, np.ndarray]
    train_data_digest: str
    # Optional full raw train-only gene axis (for PCA gene embedding E when eval axis is a subset).
    embedding_gene_names: tuple[str, ...] | None = None
    embedding_gene_axis_digest: str | None = None
    embedding_ctrl_mean: np.ndarray | None = None
    embedding_train_profiles: Mapping[str, np.ndarray] | None = None
    embedding_data_digest: str | None = None


@runtime_checkable
class ProfilePredictor(Protocol):
    """Minimal protocol implemented by all Bio expression-profile predictors."""

    def fit(self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec) -> None:
        """Fit predictor parameters strictly on ``train_data``."""

    def predict(self, perturbation_ids: Sequence[str]) -> dict[str, np.ndarray]:
        """Predict one ``(n_genes,)`` float vector per requested perturbation ID."""


class TrainMeanDummyPredictor:
    """Reference dummy predictor returning ``train_mean`` for every perturbation."""

    def __init__(self) -> None:
        self._train_mean: np.ndarray | None = None

    def fit(self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec) -> None:
        if spec.dataset_id != train_data.dataset_id:
            raise ValueError(
                f"spec.dataset_id ({spec.dataset_id!r}) != train_data.dataset_id ({train_data.dataset_id!r})"
            )
        if spec.train_data_digest != train_data.train_data_digest:
            raise ValueError("spec.train_data_digest does not match train_data.train_data_digest")
        if spec.gene_axis_digest != train_data.gene_axis_digest:
            raise ValueError("spec.gene_axis_digest does not match train_data.gene_axis_digest")
        ordered = [train_data.train_profiles[p] for p in sorted(train_data.train_profiles)]
        self._train_mean = np.mean(np.vstack(ordered), axis=0).astype(np.float64, copy=False)

    def predict(self, perturbation_ids: Sequence[str]) -> dict[str, np.ndarray]:
        if self._train_mean is None:
            raise RuntimeError("predictor must be fit before calling predict()")
        if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
            raise ValueError("perturbation_ids must be a non-empty sequence of strings")
        return {pert: self._train_mean.copy() for pert in perturbation_ids}


__all__ = [
    "ProfilePredictor",
    "TrainMeanDummyPredictor",
    "TrainOnlyProfileData",
]
