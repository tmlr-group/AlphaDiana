"""AIME checker coverage plus the canonical benchmark API seam.

Gold is not bundled with the package: it comes from the private projection of a
prepared dataset, so these tests supply their own fixtures.
"""

from __future__ import annotations

from alphadiana.scorer.formal import check_integer_answer, normalize_integer_answer




def test_checker_is_integer_normalized() -> None:
    assert check_integer_answer("204", "204") is True
    assert check_integer_answer("$204$", "204") is True
    assert check_integer_answer("204.", "204") is True
    assert check_integer_answer("205", "204") is False
    assert check_integer_answer(None, "204") is None
    assert check_integer_answer("no number here", "204") is None


def test_checker_rejects_disclaimers_and_prose() -> None:
    assert check_integer_answer("204 is not justified", "204") is None
    assert check_integer_answer("I cannot solve this; maybe 204?", "204") is None
    assert check_integer_answer("between 1 and 2", "1") is None


def test_checker_accepts_integral_decimal_and_prefixes() -> None:
    assert check_integer_answer("204.0", "204") is True
    assert check_integer_answer("answer: 204", "204") is True
    assert check_integer_answer("= 204", "204") is True
