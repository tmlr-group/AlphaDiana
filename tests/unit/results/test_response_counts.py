"""Response completion and scoring eligibility are separate observations."""

import pytest

from alphadiana.analysis.export import ReportGenerator


@pytest.mark.parametrize(
    "answers,reasons,expected",
    [
        (["42"], ["stop"], (1, 0, 1)),
        ([None], ["timeout"], (0, 1, 1)),
        (["42", None], ["stop", "timeout"], (1, 1, 2)),
        ([0], ["stop"], (1, 0, 1)),
    ],
)
def test_summary_separates_answers_timeouts_and_scores(answers, reasons, expected):
    records = [
        {
            "task_id": str(i),
            "predicted": answer,
            "finish_reason": reason,
            "correct": answer is not None,
            "score": float(answer is not None),
            "score_status": "valid_scored",
        }
        for i, (answer, reason) in enumerate(zip(answers, reasons))
    ]
    summary = ReportGenerator().summarize(records)
    assert (summary.answered, summary.timed_out, summary.valid_scored) == expected
    assert summary.mean_score == sum(r["score"] for r in records) / len(records)


def test_summary_counts_latest_sample_and_partial_visible_timeout():
    base = {
        "task_id": "one",
        "sample_index": 0,
        "correct": False,
        "score": 0.0,
        "score_status": "valid_scored",
        "predicted": None,
        "finish_reason": "timeout",
    }
    summary = ReportGenerator().summarize(
        [
            base,
            {**base, "attempt": 2, "raw_output": "Partial answer"},
        ]
    )
    assert (summary.answered, summary.timed_out, summary.valid_scored) == (1, 1, 1)
