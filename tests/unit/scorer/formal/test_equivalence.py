"""Deterministic answer normalization + equivalence (consensus-voting layer)."""

from __future__ import annotations

from alphadiana.scorer.formal import answers_equivalent, normalize_final_answer

# ---- normalize_final_answer: one class of noise per test ----


def test_normalize_strips_markdown_bold() -> None:
    assert normalize_final_answer("**204**") == "204"


def test_normalize_strips_backticks() -> None:
    assert normalize_final_answer("`204`") == "204"


def test_normalize_strips_math_delimiters() -> None:
    assert normalize_final_answer("$204$") == "204"


def test_normalize_unwraps_latex_text() -> None:
    assert normalize_final_answer("\\text{204}") == "204"


def test_normalize_keeps_frac_content() -> None:
    # A \frac is a legitimate answer form, not noise; equivalence handles its value.
    assert normalize_final_answer("\\frac{408}{2}") == "\\frac{408}{2}"


def test_normalize_case_folds_and_drops_trailing_punctuation() -> None:
    assert normalize_final_answer("Yes.") == "yes"


def test_normalize_strips_answer_prefix_wrappers() -> None:
    assert normalize_final_answer("The final answer is 204.") == "204"
    assert normalize_final_answer("Answer: 204") == "204"
    assert normalize_final_answer("answer = 204") == "204"


def test_normalize_strips_layered_noise() -> None:
    assert normalize_final_answer("**The answer is $\\text{204}$.**") == "204"


def test_normalize_none_and_empty_return_none() -> None:
    assert normalize_final_answer(None) is None
    assert normalize_final_answer("") is None
    assert normalize_final_answer("  ") is None
    assert normalize_final_answer("**$``$**") is None


def test_normalize_is_idempotent() -> None:
    samples = [
        "**204**",
        "$\\text{204}$",
        "The final answer is Yes.",
        "\\frac{408}{2}",
        "`x = 7`",
        "204.0",
    ]
    for sample in samples:
        once = normalize_final_answer(sample)
        assert once is not None
        assert normalize_final_answer(once) == once


# ---- answers_equivalent ----


def test_equivalent_across_markdown_and_math_noise() -> None:
    assert answers_equivalent("**204**", "$204$")
    assert answers_equivalent("`204`", "204")


def test_equivalent_across_latex_wrappers() -> None:
    assert answers_equivalent("\\text{204}", "204")


def test_equivalent_case_whitespace_punctuation() -> None:
    assert answers_equivalent("Yes.", "yes")
    assert answers_equivalent("  YES  ", "yes")


def test_numeric_equivalence_int_vs_float() -> None:
    assert answers_equivalent("204", "204.0")


def test_numeric_equivalence_frac() -> None:
    assert answers_equivalent("\\frac{408}{2}", "204")
    assert answers_equivalent("0.5", "\\frac{1}{2}")


def test_numeric_equivalence_is_exact_rational_not_float() -> None:
    # 1/3 has no finite decimal expansion; a float round-trip would blur this.
    assert not answers_equivalent("\\frac{1}{3}", "0.3333333333333333")
    assert answers_equivalent("\\frac{1}{3}", "\\frac{2}{6}")


def test_numeric_equivalence_leading_zeros() -> None:
    assert answers_equivalent("023", "23")


def test_non_equivalent_numbers_and_strings() -> None:
    assert not answers_equivalent("204", "205")
    assert not answers_equivalent("x=7", "x=8")


def test_zero_denominator_frac_is_not_numeric() -> None:
    assert not answers_equivalent("\\frac{1}{0}", "204")
    # Identical text still matches on the string layer, degenerate or not.
    assert answers_equivalent("\\frac{1}{0}", "\\frac{1}{0}")


def test_none_and_empty_never_equivalent() -> None:
    assert not answers_equivalent(None, None)
    assert not answers_equivalent(None, "204")
    assert not answers_equivalent("204", None)
    assert not answers_equivalent("", "")
    assert not answers_equivalent("  ", "204")
