"""Unit tests for Item 5 CPA adapter contract (runs without cpa/torch installed)."""

from __future__ import annotations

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


def test_cpa_adapter_conforms_to_protocol_and_validates_spec_and_embedding(tmp_path: Path) -> None:
    assert "cpa" not in sys.modules
    predictor = CpaGeneEmbeddingPredictor()
    assert isinstance(predictor, ProfilePredictor)

    with pytest.raises(RuntimeError, match="must be fit"):
        predictor.predict(["GENE000+ctrl"])

    rng = np.random.default_rng(0)
    genes = [f"GENE{i:03d}" for i in range(20)]
    conds = ["ctrl"] * 4 + [f"GENE{i:03d}+ctrl" for i in range(18) for _ in range(3)]
    h5 = tmp_path / "tiny_cpa.h5ad"
    ad.AnnData(
        X=rng.uniform(0.0, 2.0, size=(len(conds), len(genes))),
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
        allowed_train_perturbations=train_data.train_perturbation_ids,
    )

    base_spec = ProfileModelSpec(
        id="cpa-norman_k562",
        family="cpa",
        dataset_id="norman_k562",
        upstream_package="cpa-tools",
        upstream_version="0.8.8",
        upstream_commit="pypi-0.8.8",
        hyperparameters={"pca_dim": 10},
        training_seed=0,
        split_manifest_digest=manifest.digest,
        gene_axis_digest=train_data.gene_axis_digest,
        gene_embedding_digest=emb.digest,
        train_data_digest=train_data.train_data_digest,
        evaluator_contract_digest=PROFILE_EVALUATOR_CONTRACT_DIGEST,
        license_disposition="mit",
        compute={"device": "cpu"},
    )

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
