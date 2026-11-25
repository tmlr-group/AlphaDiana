"""Tests for the public/private Tahoe drug-task boundary."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import pytest

from alphadiana.data_preprocess.bio import prepare_drug_perturbation_task


def _inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    state_results = tmp_path / "state-results.csv"
    pd.DataFrame(
        {
            "context": ["C32", "C32", "OTHER"],
            "perturbation": [
                "[('Caffeine', 0.05, 'uM')]",
                "[('Ethanol', 5.0, 'uM')]",
                "[('Caffeine', 5.0, 'uM')]",
            ],
            "predicted_de_count": [12, 4, 3],
            "predicted_effect_rms": [0.8, 0.1, 0.2],
            "predicted_effect_abs_mean": [0.4, 0.05, 0.1],
            "predicted_top50_abs_mean": [1.2, 0.2, 0.3],
            "state_mse_delta": [0.7, 0.2, 0.1],
            "floor_mse_delta": [0.4, 0.5, 0.3],
        }
    ).to_csv(state_results, index=False)
    metadata = tmp_path / "metadata.parquet"
    pd.DataFrame(
        {
            "drug": ["Caffeine", "Ethanol"],
            "canonical_smiles": ["Cn1c(=O)c2c(ncn2C)n(C)c1=O", "CCO"],
            "pubchem_cid": [2519, 702],
        }
    ).to_parquet(metadata, index=False)
    model_artifact = tmp_path / "pert_onehot_map.pt"
    model_artifact.write_bytes(b"released-model-artifact")
    return state_results, metadata, model_artifact


def test_preparation_freezes_public_state_evidence_and_separates_truth(tmp_path: Path) -> None:
    state_results, metadata, model_artifact = _inputs(tmp_path)

    task, labels = prepare_drug_perturbation_task(
        state_results=state_results,
        drug_metadata=metadata,
        model_artifact=model_artifact,
        context="C32",
    )

    assert [row.candidate_id for row in task.candidates] == [
        "Caffeine::0.05uM",
        "Ethanol::5uM",
    ]
    assert labels.model_failure == (True, False)
    serialized_public_task = json.dumps(asdict(task), sort_keys=True)
    assert "state_mse_delta" not in serialized_public_task
    assert "floor_mse_delta" not in serialized_public_task
    assert "model_failure" not in serialized_public_task
    assert task.state_evidence[0].predicted_de_count == 12


def test_preparation_refuses_missing_metadata_and_duplicate_conditions(tmp_path: Path) -> None:
    state_results, metadata, model_artifact = _inputs(tmp_path)
    frame = pd.read_csv(state_results)
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    frame.to_csv(state_results, index=False)

    with pytest.raises(ValueError, match="duplicate compound-dose"):
        prepare_drug_perturbation_task(
            state_results=state_results,
            drug_metadata=metadata,
            model_artifact=model_artifact,
            context="C32",
        )


def test_real_tahoe_assets_when_explicitly_granted() -> None:
    """Opt-in acceptance against public cached data; paths never enter artifacts."""

    frame = os.environ.get("ALPHAAPOLLO_TAHOE_STATE_RESULTS")
    metadata = os.environ.get("ALPHAAPOLLO_TAHOE_DRUG_METADATA")
    model_artifact = os.environ.get("ALPHAAPOLLO_TAHOE_MODEL_ARTIFACT")
    if not all((frame, metadata, model_artifact)):
        pytest.skip("real Tahoe assets were not explicitly granted")

    task, labels = prepare_drug_perturbation_task(
        state_results=Path(frame),
        drug_metadata=Path(metadata),
        model_artifact=Path(model_artifact),
        context="C32",
    )

    assert len(task.candidates) == 735
    assert len({row.compound for row in task.candidates}) == 268
    assert sum(labels.model_failure) == 11
    assert task.model_revision == (
        "arcinstitute/ST-HVG-Tahoe@ca6b751972493f8448e3256d1340ae70ad43e1e7"
    )
    assert task.metadata_source == "tahoebio/Tahoe-100M:metadata"
