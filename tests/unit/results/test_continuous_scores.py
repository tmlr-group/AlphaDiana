"""Continuous opt-in preserves the existing binary score and failure semantics."""

import pytest

from alphadiana.analysis.export import ReportGenerator
from alphadiana.results.statistics import RunStatistics, compute_reliability_summary
from alphadiana.results.status import infer_score_status

CONTRACT = {
    "schema_version": 1,
    "kind": "continuous",
    "primary_metric": "recall_at_budget",
}


def record(value=0.4):
    return {
        "task_id": "a",
        "sample_index": 0,
        "correct": None,
        "score": value,
        "score_metadata": {
            "score_contract": CONTRACT,
            "metrics": {"recall_at_budget": value, "recall_at_fdr": 0.6},
        },
    }


@pytest.mark.parametrize("value", [0.0, 0.4, 1.0])
@pytest.mark.parametrize("explicit", [False, True])
def test_declared_finite_continuous_scores_are_valid_without_a_boolean(value, explicit):
    row = record(value)
    if explicit:
        row["score_status"] = "valid_scored"
    assert infer_score_status(row) == "valid_scored"
    report = ReportGenerator().summarize([row], {"score_contract": CONTRACT})
    assert report.completed == 1 and report.mean_score == value
    assert (
        report.accuracy
        is report.accuracy_total
        is report.pass_at_k
        is report.avg_at_k
        is None
    )
    text = ReportGenerator().to_markdown(report)
    assert "recall_at_budget" in text and "Accuracy" not in text and "Pass@" not in text


@pytest.mark.parametrize("value", [None, True, float("nan"), float("inf")])
def test_missing_or_invalid_numeric_measurements_stay_unscored(value):
    assert infer_score_status(record(value)) == "unscored"


@pytest.mark.parametrize("metadata", [None, {}, [], "invalid"])
def test_missing_metric_metadata_stays_unscored_without_breaking_reports(metadata):
    row = {
        "task_id": "missing-metrics",
        "correct": None,
        "score": 0.4,
        "score_contract": CONTRACT,
    }
    if metadata is not None:
        row["score_metadata"] = metadata
    assert infer_score_status(row) == "unscored"
    report = ReportGenerator().summarize([row], {"score_contract": CONTRACT})
    assert (
        report.completed == 0 and report.mean_score is None and report.accuracy is None
    )


def test_metadata_does_not_promote_failure_or_undeclared_none_correctness():
    assert (
        infer_score_status({"task_id": "a", "correct": None, "score": 0.4})
        == "unscored"
    )
    row = record()
    row["error"] = {"error_type": "scorer_error"}
    assert infer_score_status(row) == "scorer_error"
    row = record()
    row["score_metadata"]["metrics"]["recall_at_budget"] = 0.3
    assert infer_score_status(row) == "unscored"
    row = record()
    row["correct"] = False
    assert infer_score_status(row) == "unscored"


def test_failed_only_continuous_runs_have_no_invented_zero():
    report = ReportGenerator().summarize(
        [
            {
                "task_id": "a",
                "correct": None,
                "score": None,
                "error": {"error_type": "scorer_error"},
            }
        ],
        {"score_contract": CONTRACT},
    )
    assert report.mean_score is None and report.completed == 0 and report.failed == 1
    assert "Not measured" in ReportGenerator().to_markdown(report)
    rates = compute_reliability_summary(
        [], {"score_contract": CONTRACT, "expected_sample_count": 1}
    )
    assert rates["benchmark_metrics"] == {} and rates["observed_valid_accuracy"] is None


def test_legacy_binary_results_keep_original_statistics():
    rows = [
        {"task_id": "a", "correct": True, "score": 1.0},
        {"task_id": "b", "correct": False, "score": 0.0},
    ]
    summary = ReportGenerator().summarize(rows)
    assert summary.accuracy == summary.mean_score == summary.pass_at_k == 0.5
    assert "Accuracy (completed) | 0.5000" in ReportGenerator().to_markdown(summary)
    assert compute_reliability_summary(rows, {})["observed_valid_accuracy"] == 0.5


def test_incompatible_contracts_are_not_averaged():
    with pytest.raises(ValueError, match="mix incompatible"):
        ReportGenerator().summarize(
            [record(), {"task_id": "b", "correct": True, "score": 1.0}]
        )


def test_latest_failure_does_not_resurrect_a_previous_good_measurement():
    rows = [
        record(),
        {
            "task_id": "a",
            "correct": None,
            "score": None,
            "error": {"error_type": "provider_error"},
        },
    ]
    stats = RunStatistics.from_records(rows, {"score_contract": CONTRACT})
    assert stats.valid == [] and stats.errors == 1


def test_continuous_timeouts_are_not_legacy_binary_zeroes():
    row = {
        "task_id": "a",
        "correct": None,
        "score": None,
        "error": {"error_type": "TimeoutError", "error": "timed out after 5 seconds"},
    }
    stats = RunStatistics.from_records([row], {"score_contract": CONTRACT})
    assert stats.valid == [] and stats.results[0]["score"] is None
    assert stats.results[0]["correct"] is None
