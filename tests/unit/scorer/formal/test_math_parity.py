"""The answer forms AlphaApollo v2's math grader accepted must still be accepted.

v3 narrowed grading to integers for a while; these cases pin the v2 behaviour
that came back, so a future simplification cannot quietly drop it again.
"""

from __future__ import annotations

import pytest

from alphadiana.scorer.math.equivalence import answers_equivalent, math_equal
from alphadiana.scorer.math.latex import fix_fracs, fix_sqrt, strip_string

pytest.importorskip("sympy")

from alphadiana.scorer.math.symbolic import (  # noqa: E402
    check_math_expression,
    latex_to_expression,
)


@pytest.mark.parametrize(
    ("candidate", "gold", "label"),
    [
        (r"\frac12", "0.5", "fraction written without braces"),
        (r"\sqrt3", r"\sqrt{3}", "root written without braces"),
        (r"\dfrac{408}{2}", "204", "display fraction"),
        (r"\tfrac{408}{2}", "204", "text fraction"),
        (r"204^{\circ}", "204", "degree mark"),
        (r"\frac{1}{2}\text{ cm}", "0.5", "trailing unit"),
        (r"\left(204\right)", "204", "sized delimiters"),
        ("204\\!", "204", "negative thin space"),
        (r"2,3", r"3,2", "unordered tuple"),
        (r"1 \pm 2", "3,-1", "plus-minus pair"),
    ],
)
def test_v2_normalization_forms_still_compare_equal(
    candidate: str, gold: str, label: str
) -> None:
    assert math_equal(candidate, gold), label


@pytest.mark.parametrize(
    ("candidate", "gold"),
    [
        ("(x + 1)**2", "x**2 + 2*x + 1"),
        (r"\frac{x}{2}+\frac{x}{2}", "x"),
        (r"\sqrt{8}", r"2\sqrt{2}"),
    ],
)
def test_symbolic_equality_survives_latex(candidate: str, gold: str) -> None:
    assert check_math_expression(candidate, gold) is True


def test_a_decimal_close_to_the_gold_is_tolerated_only_when_scoring() -> None:
    # v2 compared with rel_tol=1e-4. Voting must stay exact, or two genuinely
    # different answers could be grouped as one.
    assert math_equal("0.3333", "1/3") is True
    assert answers_equivalent("0.3333", "1/3") is False


@pytest.mark.parametrize(
    ("candidate", "gold", "expected"),
    [
        ("1,2", "12", False),
        ("12", "1,2", False),
        ("1,234", "1234", True),
        ("1,234", "234,1", False),
        ("(1,234)", "1234", False),
        ("-1,234.56", "-1234.56", True),
        (r"\frac{1,234}{2}", "617", True),
    ],
)
def test_expression_grader_distinguishes_grouped_numbers_from_sequences(
    candidate: str, gold: str, expected: bool
) -> None:
    assert math_equal(candidate, gold) is expected
    assert check_math_expression(candidate, gold) is expected


def test_wrong_answers_stay_wrong() -> None:
    assert check_math_expression("41", "42") is False
    assert check_math_expression("x+1", "x+2") is False


def test_latex_helpers_repair_partial_markup() -> None:
    assert fix_fracs(r"\frac12") == r"\frac{1}{2}"
    assert fix_sqrt(r"\sqrt3") == r"\sqrt{3}"
    assert strip_string(r"204^{\circ}") == "204"
    assert latex_to_expression(r"\frac{\sqrt{3}}{2}") == "((sqrt(3))/(2))"


@pytest.mark.parametrize(
    ("candidate", "gold", "expected"),
    [
        ("1e400", "2e400", False),
        ("1e400", "1.00001e400", True),
        ("1e-400", "2e-400", False),
        ("1e-400", "1.00001e-400", True),
        ("0", "1e-400", False),
        ("-1e400", "1e400", False),
    ],
)
def test_decimal_tolerance_preserves_extreme_magnitudes(candidate, gold, expected):
    assert math_equal(candidate, gold) is expected
    assert answers_equivalent(candidate, gold) is False


@pytest.mark.parametrize(
    ("candidate", "gold", "expected"),
    [
        ("9999", "10000", True),
        ("9998.9999", "10000", False),
        ("-9999", "-10000", True),
        ("-9998.9999", "-10000", False),
    ],
)
def test_decimal_tolerance_keeps_inclusive_relative_boundary(candidate, gold, expected):
    assert math_equal(candidate, gold) is expected
    assert math_equal(gold, candidate) is expected
