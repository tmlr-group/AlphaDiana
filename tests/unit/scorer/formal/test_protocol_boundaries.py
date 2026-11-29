"""Formal policy versions pin legacy meaning separately from online voting."""

import pytest

from alphadiana.scorer.formal.registry import get_grader
from alphadiana.scorer.math.equivalence import answers_equivalent, math_equal


@pytest.mark.parametrize(
    ("grader_id", "protocol"),
    [
        ("integer_answer", "apollo.integer_answer.v1"),
        ("math_expression", "apollo.math_expression.v2"),
        ("exact_match", "apollo.exact_match.v1"),
        ("environment_success", "apollo.environment_success.v1"),
    ],
)
def test_formal_protocol_identity_is_explicit(grader_id, protocol):
    assert get_grader(grader_id).protocol == protocol


@pytest.mark.parametrize(
    ("candidate", "gold", "expected"),
    [
        ("50%", "50", True),
        ("50%", "0.5", False),
        (r"\frac{1}{2}\text{ cm}", "0.5", True),
        (r"\frac{2}{4}", "0.5", True),
        ("2,3", "3,2", True),
        (r"1 \pm 2", "3,-1", True),
        ("0.3333", "1/3", True),
        ("0.34", "1/3", False),
    ],
)
def test_formal_math_preserves_percent_unit_fraction_and_multianswer_rules(
    candidate, gold, expected
):
    assert math_equal(candidate, gold) is expected


def test_tolerant_scoring_does_not_change_exact_grouping():
    assert math_equal("0.3333", "1/3")
    assert not answers_equivalent("0.3333", "1/3")
