"""Keep the migration comparison strict at business-value boundaries."""

import pytest

from scripts.validation import compare_saved_runs


@pytest.mark.parametrize(
    ("observed", "field"),
    [
        ({"score": True, "status": "valid", "selected": ["a", "b"]}, "run.score"),
        ({"score": 0, "status": "error", "selected": ["a", "b"]}, "run.status"),
        ({"score": 0, "status": "valid", "selected": ["b", "a"]}, r"run.selected\[0\]"),
        ({"score": 0, "selected": ["a", "b"]}, "missing"),
    ],
)
def test_same_score_does_not_hide_a_changed_outcome(observed, field):
    expected = {"score": 0, "status": "valid", "selected": ["a", "b"]}
    with pytest.raises(ValueError, match=field):
        compare_saved_runs.require_same_value(expected, observed, "run")


def test_matching_records_keep_dictionary_key_order_irrelevant():
    compare_saved_runs.require_same_value(
        {"score": 0, "status": "valid"}, {"status": "valid", "score": 0}, "run"
    )
