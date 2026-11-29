"""Item 4: scGen adapter (``scgen-latent-mean-shift``) for bio_profile_pred.

Upstream ``theislab/scgen`` (``SCGENVAE``) is an unconditional VAE with no
perturbation input. Per Decision D1, this adapter trains ``scgen.SCGEN`` strictly
on train-split + control cells over the full evaluation gene axis, computes the
macro-averaged latent shift across training perturbations relative to control
cells, shifts all control cells in latent space by that mean shift, decodes them
back to expression space, and returns the decoded mean profile for every unseen
perturbation.

All results from this adapter are labeled **not paper-comparable**.
Heavy ML dependencies (``scgen``, ``scvi-tools``, ``torch``, ``anndata``) are
imported lazily inside :meth:`fit` so core ``alphadiana`` stays dependency-free.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .protocol import TrainOnlyProfileData
from .spec import ProfileModelSpec


class ScgenLatentMeanShiftPredictor:
    """``scgen-latent-mean-shift`` implementation of :class:`ProfilePredictor`."""

    def __init__(self) -> None:
        self._predicted_mean: np.ndarray | None = None
        self._latent_shift_norm: float | None = None
        self._eval_gene_axis_digest: str | None = None

    @property
    def latent_shift_norm(self) -> float | None:
        """L2 norm of the mean training latent shift ``delta_bar``."""
        return self._latent_shift_norm

    def fit(self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec) -> None:
        if spec.family != "scgen":
            raise ValueError(f"ScgenLatentMeanShiftPredictor requires family='scgen'; got {spec.family!r}")
        if spec.dataset_id != train_data.dataset_id:
            raise ValueError(
                f"spec.dataset_id ({spec.dataset_id!r}) != train_data.dataset_id ({train_data.dataset_id!r})"
            )
        if spec.train_data_digest != train_data.train_data_digest:
            raise ValueError("spec.train_data_digest does not match train_data.train_data_digest")
        if spec.gene_axis_digest != train_data.gene_axis_digest:
            raise ValueError("spec.gene_axis_digest does not match train_data.gene_axis_digest")
        if train_data.ctrl_cells.shape[0] == 0 or train_data.train_cells.shape[0] == 0:
            raise ValueError(
                "ScgenLatentMeanShiftPredictor requires single-cell matrices "
                "(load with store_cell_matrices=True)"
            )

        # Lazy imports so importing this module does not require scgen/torch.
        import anndata as ad
        import pandas as pd
        import scgen
        import scvi
        import torch

        hp = spec.hyperparameters
        n_hidden = int(hp.get("n_hidden", 800))
        n_latent = int(hp.get("n_latent", 100))
        n_layers = int(hp.get("n_layers", 2))
        dropout_rate = float(hp.get("dropout_rate", 0.2))
        max_epochs = int(hp.get("max_epochs", 100))
        batch_size = int(hp.get("batch_size", 128))
        early_stopping = bool(hp.get("early_stopping", True))
        early_stopping_patience = int(hp.get("early_stopping_patience", 25))
        decode_batch_size = int(hp.get("decode_batch_size", 512))
        use_gpu = bool(hp.get("use_gpu", torch.cuda.is_available()))

        scvi.settings.seed = int(spec.training_seed)
        torch.manual_seed(int(spec.training_seed))
        np.random.seed(int(spec.training_seed))

        n_ctrl = train_data.ctrl_cells.shape[0]
        n_train = train_data.train_cells.shape[0]
        x_all = np.vstack(
            [
                np.asarray(train_data.ctrl_cells, dtype=np.float32),
                np.asarray(train_data.train_cells, dtype=np.float32),
            ]
        )
        cond_labels = [train_data.control_token] * n_ctrl + list(train_data.train_cell_perturbations)
        obs = pd.DataFrame(
            {
                "condition": pd.Categorical(cond_labels),
                "cell_type": pd.Categorical([train_data.dataset_id] * (n_ctrl + n_train)),
            }
        )
        var = pd.DataFrame({"gene_name": list(train_data.eval_gene_names)})
        adata = ad.AnnData(X=x_all, obs=obs, var=var)

        scgen.SCGEN.setup_anndata(adata, batch_key="condition", labels_key="cell_type")
        model = scgen.SCGEN(
            adata,
            n_hidden=n_hidden,
            n_latent=n_latent,
            n_layers=n_layers,
            dropout_rate=dropout_rate,
        )
        model.train(
            max_epochs=max_epochs,
            batch_size=batch_size,
            early_stopping=early_stopping,
            early_stopping_patience=early_stopping_patience,
            use_gpu=use_gpu,
        )

        # Compute latent embeddings for control and each training perturbation.
        z_all = np.asarray(model.get_latent_representation(adata), dtype=np.float64)
        z_ctrl = z_all[:n_ctrl]
        z_ctrl_mean = np.mean(z_ctrl, axis=0)

        z_train = z_all[n_ctrl:]
        pert_to_idx: dict[str, list[int]] = {}
        for idx, pert in enumerate(train_data.train_cell_perturbations):
            pert_to_idx.setdefault(pert, []).append(idx)

        pert_latent_means = [
            np.mean(z_train[np.asarray(pert_to_idx[p], dtype=np.int64)], axis=0)
            for p in sorted(train_data.train_perturbation_ids)
        ]
        delta_bar = np.mean(np.vstack(pert_latent_means), axis=0) - z_ctrl_mean
        self._latent_shift_norm = float(np.linalg.norm(delta_bar))

        # Apply mean training latent shift to every control cell and decode.
        z_shifted = (z_ctrl + delta_bar[None, :]).astype(np.float32)
        model.module.eval()
        device = next(model.module.parameters()).device
        decoded_chunks: list[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, z_shifted.shape[0], decode_batch_size):
                batch_z = torch.as_tensor(
                    z_shifted[start : start + decode_batch_size],
                    dtype=torch.float32,
                    device=device,
                )
                px = model.module.generative(batch_z)["px"].detach().cpu().numpy()
                decoded_chunks.append(px.astype(np.float64, copy=False))

        decoded_all = np.vstack(decoded_chunks)
        pred_mean = np.mean(decoded_all, axis=0)
        if not np.all(np.isfinite(pred_mean)):
            raise ValueError("scGen decoded prediction contains non-finite values")
        self._predicted_mean = pred_mean
        self._eval_gene_axis_digest = train_data.gene_axis_digest

    def predict(self, perturbation_ids: Sequence[str]) -> dict[str, np.ndarray]:
        if self._predicted_mean is None:
            raise RuntimeError("ScgenLatentMeanShiftPredictor must be fit before calling predict()")
        if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
            raise ValueError("perturbation_ids must be a non-empty sequence of strings")
        return {pert: self._predicted_mean.copy() for pert in perturbation_ids}


__all__ = ["ScgenLatentMeanShiftPredictor"]
