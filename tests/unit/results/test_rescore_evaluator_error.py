import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import Scorer, ScoreResult


class RecoveredScorer(Scorer):
    name = "recovered_fixture"

    def score(self, task, response):
        return ScoreResult(True, 2380.0, task.ground_truth, response.answer)


@pytest.mark.parametrize(
    "error_type",
    [
        "ALEBenchEvaluationError",
        "alphadiana.benchmarks.ale_bench.ALEBenchEvaluationError",
    ],
)
def test_successful_rescore_supersedes_ale_evaluator_failure(tmp_path, error_type):
    store = ResultStore(str(tmp_path), "failed")
    error = {"error_type": error_type, "error": "private judge returned INTERNAL_ERROR"}
    store.append_error(
        BenchmarkTask("task", "Solve the task", "source"),
        response=AgentResponse("retained source", finish_reason="completed"),
        error=error,
    )
    original = Artifacts(store.path)
    saved = original.path.read_bytes()

    recovered = original.rescore(RecoveredScorer())
    record = recovered.records()[0]

    assert record["score"] == 2380.0
    assert record["score_status"] == "valid_scored"
    assert record["rescoring"]["original_error"] == error
    assert record["rescoring"]["original_score_status"] == "scorer_error"
    assert not record.get("error")
    assert original.path.read_bytes() == saved


@pytest.mark.parametrize("error_type", ["RuntimeError", "ReadTimeout", "AgentError"])
def test_rescore_keeps_unrelated_solver_failure(tmp_path, error_type):
    store = ResultStore(str(tmp_path), "failed")
    error = {"error_type": error_type, "error": "original solver failure"}
    store.append_error(
        BenchmarkTask("task", "Solve the task", "source"),
        response=AgentResponse("retained source"),
        error=error,
    )
    original = Artifacts(store.path)
    status = original.records()[0]["score_status"]

    recovered = original.rescore(RecoveredScorer()).records()[0]

    assert recovered["error"] == error
    assert recovered["score_status"] == status != "valid_scored"
