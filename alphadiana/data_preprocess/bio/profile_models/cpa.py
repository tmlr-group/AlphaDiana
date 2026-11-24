"""Item 5: CPA adapter using train-only PCA gene embeddings ``E[gene]``.

Upstream ``cpa-tools==0.8.8`` (``theislab/cpa``) learns a discrete lookup table
``nn.Embedding(n_perts, n_latent)`` inside ``PerturbationNetwork``, which cannot
generalize to unseen single-gene perturbations held out by ``ProfileSplitManifest``.

Adaptation relative to upstream CPA (zero modifications to upstream code):
1. Construct a frozen ``nn.Embedding`` table populated with the centered
   train-only PCA gene embedding ``E_centered[gene]`` (zero vector for any gene
   absent from ``E``, per Decision D2) and pass it via ``CPAModule``'s built-in
   ``drug_embeddings`` argument, which activates upstream
   ``PerturbationNetwork.pert_transformation = nn.Linear(K, n_latent)``.
2. Set ``doser_type="linear"`` (no per-perturbation learned dose parameters) with
   ``dose_val = "0.0"`` for control cells and ``"1.0"`` for single-gene
   perturbations, and ``recon_loss="gauss"`` (``is_count_data=False``) for
   ``log1p``-normalized expression profiles.
3. At prediction time for any unseen perturbation ``p``, compute
   ``z_pert = pert_transformation(E_centered[gene])`` (or ``pert_transformation(0)``
   when ``gene`` is absent from ``E``), add it to the encoded basal latent states
   of the exact control cell set ``train_data.ctrl_cells``, decode via
   ``CPAModule.generative(z)["px"].loc``, and average across control cells.

All results from this adapter are labeled **not paper-comparable**.
Heavy ML dependencies (``cpa``, ``scvi-tools``, ``torch``, ``anndata``) are
imported lazily inside :meth:`fit` so core ``alphadiana`` stays dependency-free.
"""

from __future__ import annotations

from collections.abc import Sequence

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
    """CPA (genetic) adapter implementing :class:`ProfilePredictor` with ``E[gene]``."""

    def __init__(self, gene_embedding: GeneEmbeddingResult | None = None) -> None:
        self._gene_embedding = gene_embedding
        self._model = None
        self._z_basal_ctrl: np.ndarray | None = None
        self._decode_batch_size: int = 512
        self._n_genes: int | None = None
        self._train_missing_embedding_count: int = 0
        self._last_predict_fallback_perturbations: tuple[str, ...] = ()

    @property
    def gene_embedding(self) -> GeneEmbeddingResult | None:
        return self._gene_embedding

    @property
    def train_missing_embedding_count(self) -> int:
        return self._train_missing_embedding_count

    @property
    def last_predict_fallback_perturbations(self) -> tuple[str, ...]:
        return self._last_predict_fallback_perturbations

    def _resolve_gene_embedding(
        self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec
    ) -> GeneEmbeddingResult:
        if spec.gene_embedding_digest is None:
            raise ValueError("CpaGeneEmbeddingPredictor requires spec.gene_embedding_digest")

        if self._gene_embedding is None:
            pca_dim = int(spec.hyperparameters.get("pca_dim", DEFAULT_LINEAR_PCA_DIM))
            include_control = bool(spec.hyperparameters.get("include_control_in_pca", True))
            if (
                train_data.embedding_gene_names is not None
                and train_data.embedding_train_profiles is not None
                and train_data.embedding_ctrl_mean is not None
            ):
                emb = compute_pca_gene_embedding(
                    train_data.embedding_train_profiles,
                    gene_names=train_data.embedding_gene_names,
                    ctrl_mean=train_data.embedding_ctrl_mean,
                    n_components=pca_dim,
                    include_control=include_control,
                    allowed_train_perturbations=train_data.train_perturbation_ids,
                )
            else:
                emb = compute_pca_gene_embedding(
                    train_data.train_profiles,
                    gene_names=train_data.eval_gene_names,
                    ctrl_mean=train_data.ctrl_mean,
                    n_components=pca_dim,
                    include_control=include_control,
                    allowed_train_perturbations=train_data.train_perturbation_ids,
                )
            self._gene_embedding = emb

        if self._gene_embedding.digest != spec.gene_embedding_digest:
            raise ValueError(
                "gene_embedding.digest does not match spec.gene_embedding_digest: "
                f"{self._gene_embedding.digest} != {spec.gene_embedding_digest}"
            )
        return self._gene_embedding

    def fit(self, train_data: TrainOnlyProfileData, spec: ProfileModelSpec) -> None:
        if spec.family != "cpa":
            raise ValueError(f"CpaGeneEmbeddingPredictor requires family='cpa'; got {spec.family!r}")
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
                "CpaGeneEmbeddingPredictor requires single-cell matrices "
                "(load with store_cell_matrices=True)"
            )

        gene_embedding = self._resolve_gene_embedding(train_data, spec)

        # Lazy imports so importing this module does not require cpa/torch.
        import anndata as ad
        import cpa
        import pandas as pd
        import scvi
        import torch
        from torch import nn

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
        model.train(
            max_epochs=max_epochs,
            use_gpu=use_gpu,
            train_size=train_size,
            batch_size=batch_size,
            plan_kwargs=plan_kwargs,
            save_path=False,
            check_val_every_n_epoch=check_val_every_n_epoch,
            early_stopping_patience=early_stopping_patience,
        )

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
                    _, z_basal = model.module.encoder(x_batch)
                else:
                    z_basal = model.module.encoder(x_batch)
                z_chunks.append(z_basal.detach().cpu().numpy().astype(np.float32, copy=False))

        self._model = model
        self._z_basal_ctrl = np.vstack(z_chunks)
        self._n_genes = len(train_data.eval_gene_names)

    def predict(self, perturbation_ids: Sequence[str]) -> dict[str, np.ndarray]:
        if self._model is None or self._z_basal_ctrl is None or self._gene_embedding is None:
            raise RuntimeError("CpaGeneEmbeddingPredictor must be fit before calling predict()")
        if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
            raise ValueError("perturbation_ids must be a non-empty sequence of strings")

        import torch

        module = self._model.module
        module.eval()
        device = next(module.parameters()).device
        k_dim = self._gene_embedding.n_components

        z_basal_tensor = torch.as_tensor(self._z_basal_ctrl, dtype=torch.float32, device=device)
        n_ctrl = z_basal_tensor.shape[0]

        predictions: dict[str, np.ndarray] = {}
        fallbacks: list[str] = []
        with torch.no_grad():
            for pert in perturbation_ids:
                gene = extract_single_gene(pert)
                vec = self._gene_embedding.lookup(gene, centered=True)
                if vec is None:
                    e_vec = np.zeros((1, k_dim), dtype=np.float32)
                    fallbacks.append(pert)
                else:
                    e_vec = vec.astype(np.float32, copy=False)[None, :]

                e_tensor = torch.as_tensor(e_vec, dtype=torch.float32, device=device)
                # Matches PerturbationNetwork.forward for doser_type='linear' with dosage=1.0.
                z_pert = module.pert_network.pert_transformation(e_tensor)  # (1, n_latent)

                sum_profile = np.zeros(self._n_genes, dtype=np.float64)
                for start in range(0, n_ctrl, self._decode_batch_size):
                    z_batch = z_basal_tensor[start : start + self._decode_batch_size] + z_pert
                    px = module.generative(z_batch)["px"]
                    loc = px.loc.detach().cpu().numpy().astype(np.float64, copy=False)
                    sum_profile += loc.sum(axis=0)

                pred_mean = sum_profile / float(n_ctrl)
                if not np.all(np.isfinite(pred_mean)):
                    raise ValueError(f"CPA prediction for {pert!r} contains non-finite values")
                predictions[pert] = pred_mean

        self._last_predict_fallback_perturbations = tuple(fallbacks)
        return predictions


__all__ = ["CpaGeneEmbeddingPredictor"]
