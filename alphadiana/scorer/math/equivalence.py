"""Decide whether two mathematical answers are the same value.

Four cheap checks, tried in order, none of which needs sympy:

1. equality after aggressive normalization;
2. exact rational equality, so ``204``, ``204.0`` and ``\\frac{408}{2}`` agree;
3. approximate numeric equality, for answers written as decimals;
4. order-insensitive comparison of a tuple, list, or ``\\pm`` pair.

Symbolic equivalence is deliberately absent here: it needs an optional
dependency and a subprocess guard, so it lives in ``symbolic`` and is tried only
after all of these have failed.

Rational comparison is exact. Step 3 applies a relative tolerance in the same
rational domain, avoiding floating-point overflow and underflow.
"""

from __future__ import annotations

import re
from fractions import Fraction

from alphadiana.scorer.math.latex import normalize_latex, strip_string
from alphacore.text import ANSWER_PREFIX_RE, strip_presentation

__all__ = [
    "answers_equivalent",
    "math_equal",
    "normalize_final_answer",
    "numerically_equal",
    "parse_number",
]

RELATIVE_TOLERANCE = 1e-4
_FRACTION_RE = re.compile(r"\\[dt]?frac\{([+-]?[\d.,]+)\}\{([+-]?[\d.,]+)\}")
_GROUPED_NUMBER_RE = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?(?:[eE][+-]?\d+)?")
_SPLIT_RE = re.compile(r"[,;]")
_PM_RE = re.compile(r"(.+?)\s*\\pm\s*(.+)")


def normalize_final_answer(text: str | None) -> str | None:
    """Strip presentation from an extracted answer, or None if nothing remains."""

    if text is None:
        return None
    current = strip_presentation(text)
    while True:
        previous = current
        current = ANSWER_PREFIX_RE.sub("", current)
        current = normalize_latex(current)
        current = strip_presentation(current)
        if current == previous:
            break
    return current.casefold() or None


def _unwrap(text: str) -> str:
    """Drop delimiters that wrap the whole value, so ``(204)`` reads as ``204``."""

    current = text.strip()
    while len(current) >= 2 and current[0] in "([{" and current[-1] in ")]}":
        inner = current[1:-1]
        if any(ch in inner for ch in "()[]{},;"):
            break
        current = inner.strip()
    return current


def _normalize_grouped_number(text: str) -> str:
    if _GROUPED_NUMBER_RE.fullmatch(text):
        return text.replace(",", "")
    return text


def parse_number(value: str) -> Fraction | None:
    """Parse an exact rational, accepting commas only as thousands separators."""

    text = _unwrap(strip_string(value))
    fraction = _FRACTION_RE.fullmatch(text)
    if fraction is not None:
        try:
            numerator = Fraction(_normalize_grouped_number(fraction.group(1)))
            denominator = Fraction(_normalize_grouped_number(fraction.group(2)))
            return numerator / denominator
        except (ValueError, ZeroDivisionError):
            return None
    if "," in text:
        numerator, separator, denominator = text.partition("/")
        text = (
            _normalize_grouped_number(numerator)
            + separator
            + _normalize_grouped_number(denominator)
        )
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None


def numerically_equal(left: str, right: str, *, tolerant: bool = False) -> bool:
    """Compare two answers as numbers.

    Exact rational comparison by default. ``tolerant`` additionally accepts a
    decimal within :data:`RELATIVE_TOLERANCE`, which is what a decimal answer to
    a fractional gold needs; it is opt-in because accepting ``0.3333`` for
    ``1/3`` is a scoring policy, not an obvious truth.
    """

    left_value, right_value = parse_number(left), parse_number(right)
    if left_value is None or right_value is None:
        return False
    if left_value == right_value:
        return True
    if not tolerant:
        return False
    # Keep the relative comparison in the exact rational domain: converting
    # first would overflow large answers or collapse distinct tiny values to 0.
    tolerance = Fraction(str(RELATIVE_TOLERANCE))
    return abs(left_value - right_value) <= tolerance * max(
        abs(left_value), abs(right_value)
    )


def _members(value: str) -> list[object] | None:
    """Split a tuple, list, or ``\\pm`` form into comparable members.

    Members are compared as numbers when every one of them parses, so
    ``1 \\pm 2`` matches ``3, -1``. v2 compared the unevaluated strings here and
    therefore missed that pair; falling back to strings keeps the symbolic cases
    it did handle.
    """

    text = strip_string(value)
    pm = _PM_RE.fullmatch(text)
    if pm is not None:
        base, offset = parse_number(pm.group(1)), parse_number(pm.group(2))
        if base is not None and offset is not None:
            return sorted([base + offset, base - offset])
        return sorted([f"{pm.group(1)}+{pm.group(2)}", f"{pm.group(1)}-{pm.group(2)}"])
    if parse_number(text) is not None:
        return None
    members = [part for part in _SPLIT_RE.split(text.strip("()[]{}")) if part]
    if len(members) < 2:
        return None
    numbers = [parse_number(member) for member in members]
    if all(number is not None for number in numbers):
        return sorted(numbers)  # type: ignore[arg-type]
    return sorted(members)


def _is_scalar_sequence_mismatch(left: str, right: str) -> bool:
    """Recognize a numeric comma-delimited sequence compared with a scalar."""

    for sequence, scalar in ((left, right), (right, left)):
        if "," not in sequence or parse_number(scalar) is None:
            continue
        members = _members(sequence)
        if members is not None and all(
            isinstance(member, Fraction) for member in members
        ):
            return True
    return False


def _equivalent(left: str | None, right: str | None, *, tolerant: bool) -> bool:
    if left is None or right is None:
        return False
    normalized_left = normalize_final_answer(left)
    normalized_right = normalize_final_answer(right)
    if not normalized_left or not normalized_right:
        return False
    if normalized_left == normalized_right:
        return True
    # Compare the aggressive normalization of the *raw* values too. Presentation
    # stripping runs before LaTeX repair, so it can bite a spacing command in
    # half ("204\\!" loses its "!" and keeps a stray backslash); the raw pass
    # never sees that intermediate state.
    if _unwrap(strip_string(left)) == _unwrap(strip_string(right)):
        return True
    if _unwrap(strip_string(normalized_left)) == _unwrap(
        strip_string(normalized_right)
    ):
        return True
    if numerically_equal(normalized_left, normalized_right, tolerant=tolerant):
        return True
    left_members, right_members = _members(normalized_left), _members(normalized_right)
    return left_members is not None and left_members == right_members


def answers_equivalent(left: str | None, right: str | None) -> bool:
    """True when two answers denote the same value, compared exactly.

    Numeric comparison is exact rational: ``\\frac{1}{3}`` and ``0.3333`` are
    *not* the same answer here. Consensus voting and result equality rely on
    that, so the tolerant reading lives in :func:`math_equal` instead.

    ``None`` or empty-after-normalization is never equivalent to anything,
    including itself: an unscoreable answer must not silently agree with another
    unscoreable one.
    """

    return _equivalent(left, right, tolerant=False)


def math_equal(left: str | None, right: str | None) -> bool:
    """Scoring-grade equality: like :func:`answers_equivalent` but tolerant.

    A decimal within :data:`RELATIVE_TOLERANCE` of the gold counts, matching
    AlphaApollo v2's ``math_equal``. Used by the expression grader, never by
    voting.
    """

    return _equivalent(left, right, tolerant=True)
