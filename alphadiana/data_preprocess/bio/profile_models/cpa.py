"""Item 5 CPA (genetic) adapter using train-only PCA gene embeddings ``E[gene]``.

Adapts upstream ``cpa-tools==0.8.8`` without modifying upstream code:
- Replaces CPA's discrete learned perturbation lookup table with frozen centered
  train-only PCA gene embeddings ``E_centered[gene]`` (``K=10``) passed via
  ``CPAModule.drug_embeddings``, activating upstream
  ``PerturbationNetwork.pert_transformation = nn.Linear(K, n_latent)``.
- Registers ``pert_network.pert_transformation`` into ``optimizer_autoencoder``
  via a PyTorch Lightning callback before the first training step (upstream
  ``cpa-tools==0.8.8`` ``CPATrainingPlan.configure_optimizers`` omits
  ``pert_transformation``) and verifies that its weights update during ``fit()``.
- Uses ``doser_type="linear"`` (no per-perturbation learned dose parameters;
  control cells receive dose 0 so ``z_pert = 0``, perturbed cells receive dose 1)
  and ``recon_loss="gauss"`` for ``log1p``-normalized expression profiles.
- Perturbed genes absent from ``E`` fall back to the zero vector of centered
  embeddings (per D2), decoded through ``pert_transformation(0)``.
- Because upstream CPA does not define unseen-gene perturbation prediction, all
  results from this adapter MUST be labeled ``not paper-comparable``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from alphadiana.data_preprocess.bio.profile.contracts import extract_single_gene
from alphadiana.data_preprocess.bio.profile.linear_baseline import (
    DEFAULT_LINEAR_PCA_DIM,
    GeneEmbeddingResult,
    compute_pca_gene_embedding,
)

from .protocol import TrainOnlyProfileData
from .spec import ProfileModelSpec


class CpaGeneEmbeddingPredictor:
    """``ProfilePredictor`` wrapping upstream ``cpa.CPA`` with PCA gene embeddings."""

    def __init__(self, *, gene_embedding: GeneEmbeddingResult | None = None) -> None:
        self._gene_embedding: GeneEmbeddingResult | None = gene_embedding
        self._model: Any = None
        self._z_basal_ctrl: np.ndarray | None = None
        self._eval_gene_names: tuple[str, ...] | None = None
        self._decode_batch_size: int = 512
        self._train_missing_embedding_count: int = 0
        self._last_predict_fallback_perturbations: tuple[str, ...] = ()
        self._pert_transformation_weight_delta_l2: float | None = None
        self._pert_transformation_bias_delta_l2: float | None = None

    @property
    def gene_embedding(self) -> GeneEmbeddingResult | None:
        return self._gene_embedding

    @property
    def train_missing_embedding_count(self) -> int:
        return self._train_missing_embedding_count

    @property
    def last_predict_fallback_perturbations(self) -> tuple[str, ...]:
        return self._last_predict_fallback_perturbations

    @property
    def pert_transformation_weight_delta_l2(self) -> float | None:
        return self._pert_transformation_weight_delta_l2

    @property
    def pert_transformation_bias_delta_l2(self) -> float | None:
        return self._pert_transformation_bias_delta_l2

    def _resolve_gene_embedding(
        self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec
    ) -> GeneEmbeddingResult:
        if spec.gene_embedding_digest is None:
            raise ValueError("CpaGeneEmbeddingPredictor requires spec.gene_embedding_digest")

        pca_dim = int(spec.hyperparameters.get("pca_dim", DEFAULT_LINEAR_PCA_DIM))
        include_control = bool(spec.hyperparameters.get("include_control_in_pca", True))
        use_raw_axis = (
            train_data.embedding_gene_names is not None
            and train_data.embedding_train_profiles is not None
            and train_data.embedding_ctrl_mean is not None
            and train_data.embedding_gene_axis_digest is not None
        )
        if use_raw_axis:
            expected_gene_names = train_data.embedding_gene_names
            expected_axis_digest = train_data.embedding_gene_axis_digest
        else:
            expected_gene_names = train_data.eval_gene_names
            expected_axis_digest = train_data.gene_axis_digest

        if self._gene_embedding is None:
            if use_raw_axis:
                assert train_data.embedding_train_profiles is not None
                assert train_data.embedding_gene_names is not None
                assert train_data.embedding_ctrl_mean is not None
                if train_data.embedding_data_digest is None:
                    raise ValueError(
                        "train_data.embedding_data_digest is required when using raw-axis PCA"
                    )
                emb = compute_pca_gene_embedding(
                    train_data.embedding_train_profiles,
                    gene_names=train_data.embedding_gene_names,
                    ctrl_mean=train_data.embedding_ctrl_mean,
                    n_components=pca_dim,
                    include_control=include_control,
                    allowed_train_perturbations=train_data.train_perturbation_ids,
                    train_data_digest=train_data.train_data_digest,
                    split_manifest_digest=train_data.split_manifest_digest,
                    embedding_data_digest=train_data.embedding_data_digest,
                )
            else:
                emb = compute_pca_gene_embedding(
                    train_data.train_profiles,
                    gene_names=train_data.eval_gene_names,
                    ctrl_mean=train_data.ctrl_mean,
                    n_components=pca_dim,
                    include_control=include_control,
                    allowed_train_perturbations=train_data.train_perturbation_ids,
                    train_data_digest=train_data.train_data_digest,
                    split_manifest_digest=train_data.split_manifest_digest,
                )
            self._gene_embedding = emb

        emb = self._gene_embedding
        emb.verify_digest()

        if tuple(emb.train_perturbation_ids) != tuple(train_data.train_perturbation_ids):
            raise ValueError(
                "gene_embedding.train_perturbation_ids does not match "
                "train_data.train_perturbation_ids (provenance/leakage guard)"
            )
        if emb.train_data_digest is None or emb.train_data_digest != train_data.train_data_digest:
            raise ValueError(
                "gene_embedding.train_data_digest is missing or does not match "
                f"train_data.train_data_digest: {emb.train_data_digest!r} != {train_data.train_data_digest!r}"
            )
        if (
            emb.split_manifest_digest is None
            or emb.split_manifest_digest != train_data.split_manifest_digest
        ):
            raise ValueError(
                "gene_embedding.split_manifest_digest is missing or does not match "
                f"train_data.split_manifest_digest: {emb.split_manifest_digest!r} != "
                f"{train_data.split_manifest_digest!r}"
            )
        if use_raw_axis:
            if (
                train_data.embedding_data_digest is None
                or emb.embedding_data_digest is None
                or emb.embedding_data_digest != train_data.embedding_data_digest
            ):
                raise ValueError(
                    "gene_embedding.embedding_data_digest is missing or does not match "
                    f"train_data.embedding_data_digest: {emb.embedding_data_digest!r} != "
                    f"{train_data.embedding_data_digest!r}"
                )
            spec_emb_data = spec.hyperparameters.get("embedding_data_digest")
            if spec_emb_data is not None and spec_emb_data != train_data.embedding_data_digest:
                raise ValueError(
                    "spec.hyperparameters['embedding_data_digest'] does not match "
                    "train_data.embedding_data_digest"
                )
        elif emb.embedding_data_digest is not None:
            raise ValueError(
                "gene_embedding.embedding_data_digest must be None when train_data has no raw embedding axis"
            )
        if emb.gene_names != expected_gene_names or emb.embedding_gene_axis_digest != expected_axis_digest:
            raise ValueError(
                "gene_embedding gene axis does not match train_data embedding axis: "
                f"{emb.embedding_gene_axis_digest!r} != {expected_axis_digest!r}"
            )
        if emb.n_components != pca_dim:
            raise ValueError(
                f"gene_embedding.n_components ({emb.n_components}) != spec pca_dim ({pca_dim})"
            )
        if emb.include_control != include_control:
            raise ValueError(
                f"gene_embedding.include_control ({emb.include_control}) != "
                f"spec include_control_in_pca ({include_control})"
            )
        spec_emb_axis = spec.hyperparameters.get("embedding_gene_axis_digest")
        if spec_emb_axis is not None and spec_emb_axis != emb.embedding_gene_axis_digest:
            raise ValueError(
                "spec.hyperparameters['embedding_gene_axis_digest'] does not match "
                "gene_embedding.embedding_gene_axis_digest"
            )
        if emb.digest != spec.gene_embedding_digest:
            raise ValueError(
                "gene_embedding.digest does not match spec.gene_embedding_digest: "
                f"{emb.digest} != {spec.gene_embedding_digest}"
            )
        return emb

    def fit(self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec) -> None:
        if spec.family != "cpa":
            raise ValueError(f"CpaGeneEmbeddingPredictor requires family='cpa'; got {spec.family!r}")
        if spec.dataset_id != train_data.dataset_id:
            raise ValueError(
                f"spec.dataset_id ({spec.dataset_id!r}) != train_data.dataset_id ({train_data.dataset_id!r})"
            )
        if spec.split_manifest_digest != train_data.split_manifest_digest:
            raise ValueError(
                "spec.split_manifest_digest does not match train_data.split_manifest_digest"
            )
        if spec.train_data_digest != train_data.train_data_digest:
            raise ValueError("spec.train_data_digest does not match train_data.train_data_digest")
        if spec.gene_axis_digest != train_data.gene_axis_digest:
            raise ValueError("spec.gene_axis_digest does not match train_data.gene_axis_digest")
        if train_data.ctrl_cells.shape[0] == 0 or train_data.train_cells.shape[0] == 0:
            raise ValueError(
                "CpaGeneEmbeddingPredictor requires single-cell matrices "
                "(load with store_cell_matrices=True)"
            )

        gene_embedding = self._resolve_gene_embedding(train_data, spec)

        # Lazy imports so importing this module does not require cpa/torch.
        import anndata as ad
        import cpa
        import pandas as pd
        import pytorch_lightning as pl
        import scvi
        import torch
        from torch import nn

        class _RegisterPertTransformationCallback(pl.Callback):
            """Include pert_transformation in optimizer_autoencoder before training begins."""

            def __init__(self) -> None:
                self.registered_param_count = 0

            def on_train_start(self, trainer: Any, pl_module: Any) -> None:
                proj = getattr(pl_module.module.pert_network, "pert_transformation", None)
                if proj is None:
                    raise RuntimeError("CPA pert_network is missing pert_transformation layer")
                if not trainer.optimizers:
                    raise RuntimeError("CPA trainer has no configured optimizers")
                opt_ae = trainer.optimizers[0]
                existing = {
                    id(param)
                    for group in opt_ae.param_groups
                    for param in group["params"]
                }
                extra = [
                    param
                    for param in proj.parameters()
                    if param.requires_grad and id(param) not in existing
                ]
                if extra:
                    opt_ae.param_groups[0]["params"].extend(extra)
                    self.registered_param_count = len(extra)

        hp = spec.hyperparameters
        n_latent = int(hp.get("n_latent", 128))
        n_hidden_encoder = int(hp.get("n_hidden_encoder", 256))
        n_layers_encoder = int(hp.get("n_layers_encoder", 3))
        n_hidden_decoder = int(hp.get("n_hidden_decoder", 256))
        n_layers_decoder = int(hp.get("n_layers_decoder", 3))
        dropout_rate_encoder = float(hp.get("dropout_rate_encoder", 0.1))
        dropout_rate_decoder = float(hp.get("dropout_rate_decoder", 0.1))
        variational = bool(hp.get("variational", False))
        max_epochs = int(hp.get("max_epochs", 100))
        batch_size = int(hp.get("batch_size", 128))
        check_val_every_n_epoch = int(hp.get("check_val_every_n_epoch", 5))
        early_stopping_patience = int(hp.get("early_stopping_patience", 10))
        train_size = float(hp.get("train_size", 0.9))
        self._decode_batch_size = int(hp.get("decode_batch_size", 512))
        use_gpu = bool(hp.get("use_gpu", torch.cuda.is_available()))

        plan_kwargs: dict[str, object] = {}
        for key in (
            "lr",
            "wd",
            "n_steps_pretrain_ae",
            "n_steps_adv_warmup",
            "n_steps_kl_warmup",
            "adv_steps",
            "reg_adv",
            "pen_adv",
            "adv_lr",
            "adv_wd",
            "n_layers_adv",
            "n_hidden_adv",
            "do_clip_grad",
            "gradient_clip_value",
            "step_size_lr",
        ):
            if key in hp:
                plan_kwargs[key] = hp[key]

        seed = int(spec.training_seed)
        scvi.settings.seed = seed
        torch.manual_seed(seed)
        np.random.seed(seed)

        n_ctrl = train_data.ctrl_cells.shape[0]
        n_train = train_data.train_cells.shape[0]
        x_all = np.vstack(
            [
                np.asarray(train_data.ctrl_cells, dtype=np.float32),
                np.asarray(train_data.train_cells, dtype=np.float32),
            ]
        )

        # Canonicalize single-gene perturbation labels to bare gene symbols so '+' never
        # splits Norman's 'GENE+ctrl'/'ctrl+GENE' unevenly in CPA.setup_anndata.
        ctrl_label = "ctrl"
        train_gene_labels = [extract_single_gene(p) for p in train_data.train_cell_perturbations]
        cond_labels = [ctrl_label] * n_ctrl + train_gene_labels
        dose_labels = ["0.0"] * n_ctrl + ["1.0"] * n_train

        obs = pd.DataFrame(
            {
                "condition": cond_labels,
                "dose_val": dose_labels,
            }
        )
        var = pd.DataFrame({"gene_name": list(train_data.eval_gene_names)})
        adata = ad.AnnData(X=x_all, obs=obs, var=var)

        # Reset upstream CPA class-level encoder registries to avoid cross-run contamination.
        cpa.CPA.pert_encoder = None
        cpa.CPA.covars_encoder = None
        cpa.CPA.pert_smiles_map = None

        cpa.CPA.setup_anndata(
            adata,
            perturbation_key="condition",
            dosage_key="dose_val",
            control_group=ctrl_label,
            is_count_data=False,
            max_comb_len=1,
        )

        # Build frozen embedding table E_centered aligned to cpa.CPA.pert_encoder.
        # Missing genes receive the zero vector of centered embeddings per D2.
        pert_encoder = dict(cpa.CPA.pert_encoder)
        k_dim = gene_embedding.n_components
        emb_weight = np.zeros((len(pert_encoder), k_dim), dtype=np.float32)
        missing_train_genes = 0
        for pert_name, idx in pert_encoder.items():
            if pert_name in ("<PAD>", ctrl_label):
                continue
            vec = gene_embedding.lookup(pert_name, centered=True)
            if vec is None:
                missing_train_genes += 1
            else:
                emb_weight[idx] = vec.astype(np.float32)
        self._train_missing_embedding_count = missing_train_genes

        drug_embeddings = nn.Embedding(
            len(pert_encoder),
            k_dim,
            padding_idx=0,
        )
        drug_embeddings.weight.data.copy_(torch.from_numpy(emb_weight))
        drug_embeddings.weight.requires_grad = False

        model = cpa.CPA(
            adata,
            n_latent=n_latent,
            recon_loss="gauss",
            doser_type="linear",
            n_hidden_encoder=n_hidden_encoder,
            n_layers_encoder=n_layers_encoder,
            n_hidden_decoder=n_hidden_decoder,
            n_layers_decoder=n_layers_decoder,
            dropout_rate_encoder=dropout_rate_encoder,
            dropout_rate_decoder=dropout_rate_decoder,
            variational=variational,
            drug_embeddings=drug_embeddings,
            seed=seed,
        )

        proj = model.module.pert_network.pert_transformation
        proj_weight_before = proj.weight.detach().cpu().clone()
        proj_bias_before = proj.bias.detach().cpu().clone() if proj.bias is not None else None
        emb_weight_before = model.module.pert_network.pert_embedding.weight.detach().cpu().clone()

        register_proj_cb = _RegisterPertTransformationCallback()
        model.train(
            max_epochs=max_epochs,
            use_gpu=use_gpu,
            train_size=train_size,
            batch_size=batch_size,
            plan_kwargs=plan_kwargs,
            save_path=False,
            check_val_every_n_epoch=check_val_every_n_epoch,
            early_stopping_patience=early_stopping_patience,
            callbacks=[register_proj_cb],
        )

        # Verify frozen PCA embedding stayed unchanged and pert_transformation actually trained.
        emb_delta = float(
            torch.linalg.norm(
                model.module.pert_network.pert_embedding.weight.detach().cpu() - emb_weight_before
            ).item()
        )
        if emb_delta != 0.0:
            raise RuntimeError(
                f"frozen PCA drug_embeddings weight changed during CPA training (delta={emb_delta})"
            )
        weight_delta = float(
            torch.linalg.norm(proj.weight.detach().cpu() - proj_weight_before).item()
        )
        bias_delta = (
            float(torch.linalg.norm(proj.bias.detach().cpu() - proj_bias_before).item())
            if proj.bias is not None and proj_bias_before is not None
            else 0.0
        )
        if max_epochs > 0 and weight_delta <= 0.0:
            raise RuntimeError(
                "CPA pert_transformation weights did not update during training; "
                "refusing to report an unlearned random projection"
            )
        self._pert_transformation_weight_delta_l2 = weight_delta
        self._pert_transformation_bias_delta_l2 = bias_delta

        # Precompute basal latent representations for the exact control cell set.
        model.module.eval()
        device = next(model.module.parameters()).device
        ctrl_x = np.asarray(train_data.ctrl_cells, dtype=np.float32)
        z_chunks: list[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, ctrl_x.shape[0], self._decode_batch_size):
                x_batch = torch.as_tensor(
                    ctrl_x[start : start + self._decode_batch_size],
                    dtype=torch.float32,
                    device=device,
                )
                if model.module.variational:
                    qz, _ = model.module.encoder(x_batch)
                    z_b = qz.loc
                else:
                    z_b = model.module.encoder(x_batch)
                z_chunks.append(z_b.detach().cpu().numpy().astype(np.float32, copy=False))

        self._z_basal_ctrl = np.vstack(z_chunks)
        self._model = model
        self._eval_gene_names = train_data.eval_gene_names

    def predict(self, perturbation_ids: Sequence[str]) -> dict[str, np.ndarray]:
        if self._model is None or self._z_basal_ctrl is None or self._gene_embedding is None:
            raise RuntimeError("CpaGeneEmbeddingPredictor must be fit before calling predict()")
        if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
            raise ValueError("perturbation_ids must be a non-empty sequence of strings")

        import torch

        model = self._model
        model.module.eval()
        device = next(model.module.parameters()).device
        pert_transform = model.module.pert_network.pert_transformation
        k_dim = self._gene_embedding.n_components
        zero_emb = np.zeros(k_dim, dtype=np.float32)

        n_ctrl = self._z_basal_ctrl.shape[0]
        n_genes = len(self._eval_gene_names or ())

        predictions: dict[str, np.ndarray] = {}
        fallbacks: list[str] = []
        with torch.no_grad():
            for pert in perturbation_ids:
                gene = extract_single_gene(pert)
                vec = self._gene_embedding.lookup(gene, centered=True)
                if vec is None:
                    emb_vec = zero_emb
                    fallbacks.append(pert)
                else:
                    emb_vec = vec.astype(np.float32, copy=False)
                z_pert = pert_transform(
                    torch.as_tensor(emb_vec, dtype=torch.float32, device=device).unsqueeze(0)
                )  # (1, n_latent)

                sum_pred = np.zeros(n_genes, dtype=np.float64)
                for start in range(0, n_ctrl, self._decode_batch_size):
                    z_b = torch.as_tensor(
                        self._z_basal_ctrl[start : start + self._decode_batch_size],
                        dtype=torch.float32,
                        device=device,
                    )
                    gen_out = model.module.generative(z_b + z_pert)
                    px_loc = gen_out["px"].loc.detach().cpu().numpy().astype(np.float64, copy=False)
                    sum_pred += px_loc.sum(axis=0)
                predictions[pert] = sum_pred / float(n_ctrl)

        self._last_predict_fallback_perturbations = tuple(fallbacks)
        return predictions


__all__ = ["CpaGeneEmbeddingPredictor"]
