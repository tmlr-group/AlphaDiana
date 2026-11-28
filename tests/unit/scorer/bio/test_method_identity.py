"""A free-text answer cannot claim a direct or saved method's identity."""

import json

import pytest
from alphadiana.benchmarks.bio.score_artifact import train_mean_scores
from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
from alphadiana.harness.direct_bio.agent import DirectBioAgent
from alphadiana.workflows.bio_example import create_fixture

from alphadiana.harness.base import AgentResponse

DIGEST = "sha256:" + "ab" * 32
# Metadata of a text-only subject (the Apollo adapter without a tool session).
TEXT_SUBJECT = {"transport": "apollo.execution.v1", "apollo_status": "completed"}
CLAIMS = {
    "agent": {"kind": "agent", "name": "apollo", "source_revision": "x"},
    "baseline_other": {"kind": "baseline", "name": "apollo", "source_revision": "x"},
    "baseline_exact_train_mean": None,
    "gears_fabricated": {
        "kind": "gears",
        "name": "gears",
        "source_revision": "x",
        "checkpoint_sha256": DIGEST,
        "feature_axis_digest": DIGEST,
        "control_digest": DIGEST,
        "control_label": "ctrl",
    },
    "state_fabricated": {
        "kind": "state",
        "name": "state",
        "source_revision": "x",
        "checkpoint_sha256": DIGEST,
        "model_spec_digest": DIGEST,
        "readout_sha256": DIGEST,
        "feature_axis_digest": DIGEST,
        "control_digest": DIGEST,
        "control_label": "ctrl",
        "predicted_cells_per_candidate": 1,
        "control_cells": 1,
    },
}


@pytest.fixture
def fixture(tmp_path):
    fixture = create_fixture(tmp_path / "fixture", full_candidate_coverage=True)
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    return fixture, task, scorer


@pytest.mark.parametrize("label", sorted(CLAIMS))
def test_text_answers_cannot_claim_another_method(fixture, label):
    fixture, task, scorer = fixture
    answer = train_mean_scores(fixture["public"]).model_dump(mode="json")
    if CLAIMS[label] is not None:
        answer["method"] = CLAIMS[label]
        answer["scores"] = [
            dict(row, hit_score=float(index))
            for index, row in enumerate(answer["scores"])
        ]
    response = AgentResponse(answer=json.dumps(answer), metadata=dict(TEXT_SUBJECT))
    with pytest.raises(ValueError):
        scorer.score(task, response)


def test_copied_direct_metadata_must_match_the_answer(fixture):
    fixture, task, scorer = fixture
    agent = DirectBioAgent()
    agent.setup({"mode": "train_mean"})
    direct = agent.solve(PerturbHDBenchmark().public_task(task))
    assert scorer.score(task, direct).score is not None

    forged = json.loads(direct.answer)
    forged["method"] = CLAIMS["state_fabricated"]
    response = AgentResponse(answer=json.dumps(forged), metadata=dict(direct.metadata))
    with pytest.raises(ValueError, match="direct_bio execution record"):
        scorer.score(task, response)

    response = AgentResponse(
        answer=direct.answer,
        metadata={**direct.metadata, "execution_mode": "offline_gwas_prior"},
    )
    with pytest.raises(ValueError, match="direct_bio execution record"):
        scorer.score(task, response)
