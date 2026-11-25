from __future__ import annotations

import pytest

from alphadiana.scorer.formal import (
    available_graders,
    check_exact_match,
    check_integer_answer,
    get_grader,
    grade,
    register_grader,
)
from alphadiana.scorer.formal.base import Grader


def test_registry_dispatches_the_declared_grader() -> None:
    assert "exact_match" in available_graders()
    assert "integer_answer" in available_graders()
    assert grade("204", "204", grader_id="integer_answer") is True
    assert grade("205", "204", grader_id="integer_answer") is False


def test_exact_match_supports_custom_data_default() -> None:
    assert check_exact_match("Answer: Blue", "Blue") is False
    assert check_exact_match("Blue", "Blue") is True
    assert check_exact_match("blue", "Blue") is False
    assert check_exact_match(None, "Blue") is None
    assert get_grader("exact_match").extract("The final answer is Blue") == "Blue"


def test_unknown_grader_names_what_is_available() -> None:
    with pytest.raises(ValueError, match=r"unknown grader_id 'nope'; available: \["):
        grade("1", "1", grader_id="nope")


def test_registered_graders_satisfy_the_protocol() -> None:
    for grader_id in available_graders():
        if grader_id == "math_expression":
            pytest.importorskip("sympy")
        grader = get_grader(grader_id)
        assert isinstance(grader, Grader)
        assert grader.grader_id == grader_id


def test_lookup_is_cached_so_graders_are_reused() -> None:
    assert get_grader("integer_answer") is get_grader("integer_answer")


def test_registration_refuses_a_silent_override() -> None:
    with pytest.raises(ValueError, match="already registered"):
        register_grader("integer_answer", lambda: get_grader("integer_answer"))


def test_unscoreable_is_none_and_never_collapsed_into_false() -> None:
    # A run nobody could score must stay distinguishable from a wrong answer, or
    # reports silently understate the model.
    assert check_integer_answer(None, "204") is None
    assert check_integer_answer("no number here", "204") is None
    assert check_integer_answer("204 is not justified", "204") is None
    assert check_integer_answer("205", "204") is False


def test_integer_grader_accepts_presentation_noise() -> None:
    for candidate in ("204", "$204$", "204.", "204.0", "= 204", "answer: 204"):
        assert check_integer_answer(candidate, "204") is True


def test_a_hostile_digit_string_does_not_abort_the_batch() -> None:
    # Round-tripping through float() would raise OverflowError outside the
    # per-cell failure boundary and take the whole threaded matrix down.
    assert check_integer_answer("9" * 1000, "204") is False
