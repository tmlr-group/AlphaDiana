"""Original scores follow the candidate bytes and never generated tests."""

import pytest

from alphadiana.audit.evidence import ExecutionEvidence
from alphadiana.audit.kvstore import TestRun as Run
from alphadiana.harness.base import AgentResponse
from tests.unit.audit.test_verification import task


def test_original_score_uses_only_selected_tests(monkeypatch):
    from alphadiana.audit.verification import KvstoreVerifier
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer

    calls = []

    def run(self, t, candidate, probe, **kwargs):
        calls.append((candidate, probe, kwargs))
        return Run(
            ExecutionEvidence("a" * 64, "b" * 64, "passed", 0, "initial/run.json"),
            {"initial/run.json": "receipt"},
        )

    monkeypatch.setattr(KvstoreVerifier, "run", run)
    scorer = KvstoreScorer()
    scorer.verifier = KvstoreVerifier(
        image="sha256:" + "a" * 64, upstream_files={}, upstream_revision="c" * 40
    )
    scorer.timeout_sec = 5
    response = AgentResponse(
        "text is not the code",
        workspace_file_contents={
            "candidate.cc": "new candidate",
            "probe.cc": "generated",
        },
    )
    score = scorer.score(task(), response)
    assert score.correct and score.score == 1.0
    assert calls[0][0:2] == ("new candidate", None)
    assert calls[0][2]["test"] == "initial.cc"
    assert response.workspace_file_contents["initial/run.json"] == "receipt"
    assert score.metadata["candidate_digest"]


def test_missing_candidate_is_not_a_passing_score():
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer

    scorer = KvstoreScorer()
    with pytest.raises(ValueError, match="candidate.cc"):
        scorer.score(task(), AgentResponse("I passed all tests"))


def test_repair_rescore_stops_before_next_test_after_deadline(monkeypatch):
    from types import SimpleNamespace

    from alphadiana.benchmarks.skysynth_kvstore import scorer as module

    now = [0]
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    started = []

    def run(t, candidate, probe, **kwargs):
        started.append(kwargs["test"])
        now[0] = 250
        return Run(
            ExecutionEvidence(
                "a" * 64, "b" * 64, "passed", 0, "initial/0/execution.json"
            ),
            {"initial/0/execution.json": "first passed"},
        )

    scorer = module.KvstoreScorer()
    scorer.timeout_sec = 30
    scorer.verifier = SimpleNamespace(run=run, provenance={})
    t = task()
    t.metadata["kvstore_initial_tests"] = ["initial.cc", "second.cc"]
    r = AgentResponse("done", workspace_file_contents={"candidate.cc": "repaired"})
    with pytest.raises(TimeoutError):
        scorer.score(t, r, deadline=240)
    assert started == ["initial.cc"]
    assert r.workspace_file_contents["initial/0/execution.json"] == "first passed"
