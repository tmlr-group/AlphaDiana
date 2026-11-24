"""Exercise score ownership through persistence, reopen, and aggregation."""

import json
from pathlib import Path

import pytest

from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


def _task() -> BenchmarkTask:
    return BenchmarkTask(task_id="t", problem="p", ground_truth="g")


@pytest.mark.parametrize("error_type", ["native_harness_protocol", "RuntimeError"])
def test_current_runtime_failure_ignores_timeout_in_retry_log(tmp_path, error_type):
    store = ResultStore(
        str(tmp_path), "runtime-error", run_metadata={"benchmark_name": "ale_bench"}
    )
    error = {
        "error_type": error_type,
        "error": "The solver did not complete its protocol",
    }
    retry_log = {
        "native_partial_response": {
            "response_json": {
                "native_events": [{"type": "llm/retry", "error": "request timed out"}]
            }
        }
    }
    store.append_error(
        _task(),
        error=error,
        response=AgentResponse(answer=None, response_json=retry_log),
    )
    path = Path(store.path)
    saved = path.read_bytes()
    for row in (json.loads(saved), store.load()[0], Artifacts(path).records()[0]):
        assert row["score_status"] == "runtime_error"
        assert row["score"] is None and row["correct"] is None
        assert row["error"] == error and row["response_json"] == retry_log
    assert not store.completed_sample_ids()
    summary = ReportGenerator().generate(store)
    assert (summary.completed, summary.failed) == (0, 1)
    assert path.read_bytes() == saved


@pytest.mark.parametrize("old_status", [None, "runtime_error", "valid_scored"])
def test_reopening_native_protocol_error_does_not_invent_a_timeout_score(
    tmp_path, old_status
):
    row = {
        "task_id": "t",
        "error": {"error_type": "native_harness_protocol"},
        "score": None,
        "correct": None,
        "raw_output": "An earlier request timed out",
    }
    if old_status is not None:
        row["score_status"] = old_status
    store = ResultStore(str(tmp_path), "old-native-error")
    path = Path(store.path)
    saved = json.dumps(row) + "\n"
    path.write_text(saved)
    for recovered in (store.load()[0], Artifacts(path).records()[0]):
        assert recovered["score_status"] == "runtime_error"
        assert recovered["error"] == row["error"]
        assert recovered["score"] is None
    assert not store.completed_sample_ids()
    summary = ReportGenerator().generate(store)
    assert (summary.completed, summary.failed) == (0, 1)
    assert path.read_text() == saved


def test_measured_native_budget_timeout_remains_a_completed_zero(tmp_path):
    store = ResultStore(str(tmp_path), "solver-deadline")
    response = AgentResponse(
        answer=None,
        finish_reason="timeout",
        metadata={"native_harness_timeout_scored_zero": True},
    )
    store.append(_task(), response, ScoreResult(False, 0.0, "g", None))
    row = store.load()[0]
    assert row["score_status"] == "valid_scored"
    assert row["score"] == 0.0 and row["correct"] is False
    assert store.completed_sample_ids() == {("t", 0)}
    summary = ReportGenerator().generate(store)
    assert (summary.completed, summary.failed, summary.mean_score) == (1, 0, 0.0)


@pytest.mark.parametrize(
    "legacy",
    [
        {"error": {"error_type": "AgentTimeoutError", "error": "timed out after 30s"}},
        {
            "score_status": "agent_error",
            "error": {"error_type": "agent_error", "error": "The operation timed out."},
            "metadata": {
                "returncode": -1,
                "opencode_error_name": "OpenCodeNonZeroExit",
            },
        },
        {
            "score_status": "runtime_error",
            "error": {"error_type": "empty_response"},
            "metadata": {"failure_reason": "empty_response"},
            "rationale": "ZeroClaw produced no assistant output; stdout contained only runtime/provider logs.",
            "raw_output": json.dumps({"event_type": "llm_request"}),
            "wall_time_sec": 9301.0,
        },
    ],
    ids=("untyped", "opencode", "zeroclaw"),
)
def test_historical_timeout_remains_scored(tmp_path, legacy):
    store = ResultStore(str(tmp_path), "legacy")
    path = Path(store.path)
    path.write_text(
        json.dumps({"task_id": "t", "score": None, "correct": None, **legacy}) + "\n"
    )
    for row in (store.load()[0], Artifacts(path).records()[0]):
        assert row["score_status"] == "valid_scored"
        assert row["score"] == 0.0 and row["correct"] is False
        assert row["metadata"]["legacy_timeout_scored_zero"] is True
    assert store.completed_sample_ids() == {("t", 0)}
