"""Canonical test-once transport with a synthetic evaluator stand-in."""

import json

import pytest

from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
from alphadiana.bio.manifest import BioContext, BioManifestTask, ProtectedEvaluator
import alphadiana.bio.manifest as manifests
from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
from alphadiana.bio.example import create_fixture
from alphadiana.harness.direct_bio.agent import DirectBioAgent
from alphadiana.scorer.bio import (
    FinalEvaluationBundle,
    TestOnceLedger,
    RankingSubmission,
    evaluate_perturb_hd,
)


@pytest.fixture
def context(tmp_path, monkeypatch):
    fixture = create_fixture(tmp_path / "fixture")
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    entry = BioManifestTask(
        public=fixture["public"],
        evaluator=ProtectedEvaluator(
            kind="protected", freeze_root="unused", ledger_root="ledger"
        ),
    )
    context = BioContext(
        entry, fixture["root"], object(), fixture["root"] / "binding.json"
    )
    monkeypatch.setattr(manifests, "task_context", lambda *a: context)
    return fixture, task, context


def response(fixture, task, mode):
    agent = DirectBioAgent()
    artifacts = {}
    if mode == "artifact":
        artifacts = {"artifacts": {task.task_id: fixture["captured"]}}
    elif mode == "gears":
        artifacts = {"artifacts": {task.task_id: fixture["captured_gears"]}}
    agent.setup(
        {
            "mode": mode,
            **artifacts,
        }
    )
    return agent.solve(PerturbHDBenchmark().public_task(task))


def test_formal_comparison_uses_one_existing_claim_and_never_reopens_test(
    context, monkeypatch
):
    fixture, task, ctx = context
    calls = []
    label_bundle = json.loads((fixture["root"] / "private/labels.json").read_text())
    labels = {(r["pert"], r["pheno"]): r["hit"] for r in label_bundle["rows"]}

    def protected(request):
        calls.append(request)
        assert set(request) == {"schema_version", "submissions"}
        return {
            "schema_version": 1,
            "aggregates": {
                name: evaluate_perturb_hd(
                    RankingSubmission.validate(
                        rows, fixture["public"].evaluation_index
                    ),
                    labels,
                ).to_wire()
                for name, rows in request["submissions"].items()
            },
        }

    evaluator = FinalEvaluationBundle(
        protected,
        TestOnceLedger(fixture["root"] / "ledger"),
        "constructed-protected-scope",
        fixture["public"].evaluation_index,
    )
    monkeypatch.setattr(
        PerturbHDScorer, "_protected_evaluator", staticmethod(lambda context: evaluator)
    )
    scorer = PerturbHDScorer()
    scorer.setup({})
    score = scorer.score(task, response(fixture, task, "train_mean"))
    assert score.correct is None and len(calls) == 1
    assert set(calls[0]["submissions"]) == {"initial", "final"}
    assert evaluator.ledger.consumed(evaluator.scope)
    with pytest.raises(ValueError, match="already consumed"):
        scorer.score(task, response(fixture, task, "train_mean"))
    with pytest.raises(ValueError, match="test-once"):
        scorer.rescore(task, response(fixture, task, "train_mean"), artifacts=None)
    assert len(calls) == 1


def test_saved_state_cannot_bypass_the_upstream_decision_contract(context, monkeypatch):
    fixture, task, ctx = context
    calls = []
    evaluator = FinalEvaluationBundle(
        lambda r: calls.append(r),
        TestOnceLedger(fixture["root"] / "ledger"),
        "constructed-state-scope",
        fixture["public"].evaluation_index,
    )
    monkeypatch.setattr(
        PerturbHDScorer, "_protected_evaluator", staticmethod(lambda context: evaluator)
    )
    scorer = PerturbHDScorer()
    scorer.setup({})
    with pytest.raises(ValueError, match="saved readout precheck"):
        scorer.score(task, response(fixture, task, "artifact"))
    assert not evaluator.ledger.consumed(evaluator.scope) and calls == []


def test_protected_backend_failure_still_consumes_claim_and_hides_diagnostics(
    context, monkeypatch
):
    fixture, task, ctx = context

    def failure(request):
        raise RuntimeError("CONSTRUCTED_LABELS_MUST_STAY_PRIVATE")

    evaluator = FinalEvaluationBundle(
        failure,
        TestOnceLedger(fixture["root"] / "ledger"),
        "constructed-failed-scope",
        fixture["public"].evaluation_index,
    )
    monkeypatch.setattr(
        PerturbHDScorer, "_protected_evaluator", staticmethod(lambda context: evaluator)
    )
    scorer = PerturbHDScorer()
    scorer.setup({})
    with pytest.raises(Exception, match="protected evaluator failed") as error:
        scorer.score(task, response(fixture, task, "train_mean"))
    assert "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE" not in str(error.value)
    assert evaluator.ledger.consumed(evaluator.scope)


def test_saved_gears_cannot_consume_protected_test_once_claim(context, monkeypatch):
    fixture, task, ctx = context
    calls = []
    evaluator = FinalEvaluationBundle(
        lambda r: calls.append(r),
        TestOnceLedger(fixture["root"] / "ledger"),
        "constructed-gears-scope",
        fixture["public"].evaluation_index,
    )
    monkeypatch.setattr(
        PerturbHDScorer, "_protected_evaluator", staticmethod(lambda context: evaluator)
    )
    scorer = PerturbHDScorer()
    scorer.setup({})
    with pytest.raises(ValueError, match="protected GEARS scores require a qualified readout precheck"):
        scorer.score(task, response(fixture, task, "gears"))
    assert not evaluator.ledger.consumed(evaluator.scope) and calls == []
