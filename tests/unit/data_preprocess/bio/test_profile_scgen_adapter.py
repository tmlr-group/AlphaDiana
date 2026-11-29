"""Unit tests for Item 4 scGen adapter contract (runs without scgen/torch installed)."""

from __future__ import annotations

import sys
from importlib.resources import as_file, files
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest

from alphadiana.data_preprocess.bio.profile import (
    PROFILE_EVALUATOR_CONTRACT_DIGEST,
    generate_single_gene_split,
)
from alphadiana.data_preprocess.bio.profile_models import (
    ProfileModelSpec,
    ProfilePredictor,
    load_train_only_h5ad,
)
from alphadiana.data_preprocess.bio.profile_models.scgen import (
    ScgenLatentMeanShiftPredictor,
)


def test_scgen_adapter_conforms_to_protocol_and_imports_lazily(tmp_path: Path) -> None:
    # Importing ScgenLatentMeanShiftPredictor must not pull in scgen or torch.
    assert "scgen" not in sys.modules
    predictor = ScgenLatentMeanShiftPredictor()
    assert isinstance(predictor, ProfilePredictor)

    with pytest.raises(RuntimeError, match="must be fit"):
        predictor.predict(["GENE000+ctrl"])

    rng = np.random.default_rng(0)
    genes = [f"GENE{i:03d}" for i in range(20)]
    conds = ["ctrl"] * 4 + [f"GENE{i:03d}+ctrl" for i in range(18) for _ in range(3)]
    h5 = tmp_path / "tiny.h5ad"
    ad.AnnData(
        X=rng.uniform(0.0, 2.0, size=(len(conds), len(genes))),
        obs=pd.DataFrame({"condition": conds}),
        var=pd.DataFrame({"gene_name": genes}),
    ).write_h5ad(h5)
    manifest = generate_single_gene_split(dataset_id="norman_k562", conditions=conds, seed=42)
    train_data = load_train_only_h5ad(h5, manifest)

    wrong_family_spec = ProfileModelSpec(
        id="wrong-family",
        family="cpa",
        dataset_id="norman_k562",
        upstream_package="scgen",
        upstream_version="2.1.1",
        upstream_commit="d79e1f04233c30f9a4eb5b8d57718127909807d7",
        hyperparameters={},
        training_seed=0,
        split_manifest_digest=manifest.digest,
        gene_axis_digest=train_data.gene_axis_digest,
        gene_embedding_digest=None,
        train_data_digest=train_data.train_data_digest,
        evaluator_contract_digest=PROFILE_EVALUATOR_CONTRACT_DIGEST,
        license_disposition="bsd-3-clause",
        compute={"device": "cpu"},
    )
    with pytest.raises(ValueError, match="family='scgen'"):
        predictor.fit(train_data, wrong_family_spec)

    bad_digest_spec = wrong_family_spec.model_copy(
        update={"family": "scgen", "train_data_digest": "sha256:" + "0" * 64}
    )
    with pytest.raises(ValueError, match="train_data_digest"):
        predictor.fit(train_data, bad_digest_spec)


def test_packaged_scgen_norman_spec_persists_d1_disposition() -> None:
    from alphadiana.data_preprocess.bio.profile_models import load_profile_model_spec

    resource = files("alphadiana.data_preprocess.bio.profile_models").joinpath(
        "scgen-latent-mean-shift-norman_k562.yaml"
    )
    with as_file(resource) as spec_path:
        spec = load_profile_model_spec(spec_path)
    assert spec.family == "scgen"
    assert spec.hyperparameters["not_paper_comparable"] is True
    assert spec.hyperparameters["unseen_gene_disposition"] == "not_applicable"
    reason = spec.hyperparameters["unseen_gene_disposition_reason"]
    assert isinstance(reason, str) and "D1" in reason and "unseen" in reason
