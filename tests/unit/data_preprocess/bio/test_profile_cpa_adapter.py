"""Unit tests for Item 5 CPA adapter contract (core tests run without cpa/torch installed)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest

from alphadiana.data_preprocess.bio.profile import (
    PROFILE_EVALUATOR_CONTRACT_DIGEST,
    compute_pca_gene_embedding,
    generate_single_gene_split,
)
from alphadiana.data_preprocess.bio.profile_models import (
    ProfileModelSpec,
    ProfilePredictor,
    load_train_only_h5ad,
)
from alphadiana.data_preprocess.bio.profile_models.cpa import CpaGeneEmbeddingPredictor


def _make_tiny_cpa_fixture(tmp_path: Path):
    rng = np.random.default_rng(0)
    genes = [f"GENE{i:03d}" for i in range(20)]
    conds = ["ctrl"] * 8 + [f"GENE{i:03d}+ctrl" for i in range(18) for _ in range(4)]
    x = rng.uniform(0.0, 2.0, size=(len(conds), len(genes))).astype(np.float32)
    h5 = tmp_path / "tiny_cpa.h5ad"
    ad.AnnData(
        X=x,
        obs=pd.DataFrame({"condition": conds}),
        var=pd.DataFrame({"gene_name": genes}),
    ).write_h5ad(h5)
    manifest = generate_single_gene_split(dataset_id="norman_k562", conditions=conds, seed=42)
    train_data = load_train_only_h5ad(h5, manifest)
    emb = compute_pca_gene_embedding(
        train_data.train_profiles,
        gene_names=train_data.eval_gene_names,
        ctrl_mean=train_data.ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
        train_data_digest=train_data.train_data_digest,
    )
    base_spec = ProfileModelSpec(
        id="cpa-norman_k562",
        family="cpa",
        dataset_id="norman_k562",
        upstream_package="cpa-tools",
        upstream_version="0.8.8",
        upstream_commit="pypi-cpa-tools-0.8.8",
        hyperparameters={"pca_dim": 10, "not_paper_comparable": True},
        training_seed=0,
        split_manifest_digest=manifest.digest,
        gene_axis_digest=train_data.gene_axis_digest,
        gene_embedding_digest=emb.digest,
        train_data_digest=train_data.train_data_digest,
        evaluator_contract_digest=PROFILE_EVALUATOR_CONTRACT_DIGEST,
        license_disposition="mit",
        compute={"device": "cpu"},
    )
    return manifest, train_data, emb, base_spec


def test_cpa_adapter_conforms_to_protocol_and_validates_spec_and_provenance(tmp_path: Path) -> None:
    assert "cpa" not in sys.modules
    predictor = CpaGeneEmbeddingPredictor()
    assert isinstance(predictor, ProfilePredictor)

    with pytest.raises(RuntimeError, match="must be fit"):
        predictor.predict(["GENE000+ctrl"])

    manifest, train_data, emb, base_spec = _make_tiny_cpa_fixture(tmp_path)

    # Wrong family rejected.
    with pytest.raises(ValueError, match="family='cpa'"):
        predictor.fit(train_data, base_spec.model_copy(update={"family": "scgen"}))

    # Missing gene_embedding_digest rejected.
    with pytest.raises(ValueError, match="gene_embedding_digest"):
        predictor.fit(train_data, base_spec.model_copy(update={"gene_embedding_digest": None}))

    # Mismatched gene_embedding_digest rejected.
    with pytest.raises(ValueError, match="gene_embedding.digest does not match"):
        predictor.fit(
            train_data,
            base_spec.model_copy(update={"gene_embedding_digest": "sha256:" + "0" * 64}),
        )

    # Provenance guard (P2 fix): an externally supplied embedding built with a held-out
    # perturbation ID must be rejected even if its digest is copied into spec.
    val_pert = manifest.perturbations_for("val")[0]
    leaked_profiles = {
        **dict(train_data.train_profiles),
        val_pert: np.ones(len(train_data.eval_gene_names), dtype=np.float64),
    }
    leaked_emb = compute_pca_gene_embedding(
        leaked_profiles,
        gene_names=train_data.eval_gene_names,
        ctrl_mean=train_data.ctrl_mean,
        n_components=10,
        allowed_train_perturbations=[*train_data.train_perturbation_ids, val_pert],
        train_data_digest=train_data.train_data_digest,
        split_manifest_digest=train_data.split_manifest_digest,
    )
    leaked_spec = base_spec.model_copy(update={"gene_embedding_digest": leaked_emb.digest})
    with pytest.raises(ValueError, match="train_perturbation_ids"):
        CpaGeneEmbeddingPredictor(gene_embedding=leaked_emb).fit(train_data, leaked_spec)

    # Provenance guard: externally supplied embedding lacking train_data_digest is rejected.
    unbound_emb = compute_pca_gene_embedding(
        train_data.train_profiles,
        gene_names=train_data.eval_gene_names,
        ctrl_mean=train_data.ctrl_mean,
        n_components=10,
        allowed_train_perturbations=train_data.train_perturbation_ids,
    )
    unbound_spec = base_spec.model_copy(update={"gene_embedding_digest": unbound_emb.digest})
    with pytest.raises(ValueError, match="train_data_digest"):
        CpaGeneEmbeddingPredictor(gene_embedding=unbound_emb).fit(train_data, unbound_spec)

    # Provenance guard: mismatched train_data_digest is rejected.
    wrong_td_emb = compute_pca_gene_embedding(
        train_data.train_profiles,
        gene_names=train_data.eval_gene_names,
        ctrl_mean=train_data.ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
        train_data_digest="sha256:" + "1" * 64,
    )
    wrong_td_spec = base_spec.model_copy(update={"gene_embedding_digest": wrong_td_emb.digest})
    with pytest.raises(ValueError, match="train_data_digest"):
        CpaGeneEmbeddingPredictor(gene_embedding=wrong_td_emb).fit(train_data, wrong_td_spec)

    # Valid provenance-bound external embedding resolves cleanly.
    valid_predictor = CpaGeneEmbeddingPredictor(gene_embedding=emb)
    resolved = valid_predictor._resolve_gene_embedding(train_data, base_spec)
    assert resolved.digest == emb.digest


@pytest.mark.skipif(
    importlib.util.find_spec("cpa") is None,
    reason="optional cpa-tools dependency not installed in core environment",
)
def test_cpa_adapter_trains_pert_transformation_weights_and_freezes_pca_table(
    tmp_path: Path,
) -> None:
    manifest, train_data, emb, base_spec = _make_tiny_cpa_fixture(tmp_path)
    train_spec = base_spec.model_copy(
        update={
            "hyperparameters": {
                "pca_dim": 10,
                "not_paper_comparable": True,
                "n_latent": 8,
                "n_hidden_encoder": 16,
                "n_layers_encoder": 1,
                "n_hidden_decoder": 16,
                "n_layers_decoder": 1,
                "max_epochs": 4,
                "batch_size": 16,
                "check_val_every_n_epoch": 2,
                "early_stopping_patience": 4,
                "lr": 1e-2,
                "use_gpu": False,
            }
        }
    )
    predictor = CpaGeneEmbeddingPredictor(gene_embedding=emb)
    predictor.fit(train_data, train_spec)
    assert predictor.pert_transformation_weight_delta_l2 is not None
    assert predictor.pert_transformation_weight_delta_l2 > 0.0

    val_perts = manifest.perturbations_for("val")
    preds = predictor.predict([*val_perts, "UNSEEN_MISSING+ctrl"])
    assert len(preds) == len(val_perts) + 1
    for vec in preds.values():
        assert vec.shape == (len(train_data.eval_gene_names),)
        assert np.all(np.isfinite(vec))
    assert predictor.last_predict_fallback_perturbations == ("UNSEEN_MISSING+ctrl",)
