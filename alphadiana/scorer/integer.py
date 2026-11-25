"""Integer-answer grading, as used by AIME-style benchmarks.

Answers are whole numbers, so both sides are normalized to ``int`` before
comparison. The parser deliberately does not search arbitrary prose for a
number: a disclaimer such as ``"204 is not justified"`` is unscoreable rather
than a false match.
"""

from __future__ import annotations

import re
from typing import ClassVar

from alphadiana.scorer.registry import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.math.final_answer import extract_final_answer

Verdict = bool | None

__all__ = ["IntegerAnswerGrader", "IntegerAnswerScorer", "check_integer_answer", "normalize_integer_answer"]

_ANSWER_PREFIX_RE = re.compile(r"^(the\s+|final\s+)*answer\s*[:=]?\s*", re.IGNORECASE)
_INT_ANSWER_RE = re.compile(r"[+-]?\d+(?:\.0+)?")


def normalize_integer_answer(value: str | None) -> int | None:
    """Parse a whole-string integer answer, or None if it is not one.

    Accepts ``"204"``, ``"$204$"``, ``"204."``, ``"204.0"``, ``"= 204"``, and a
    leading ``"answer:"`` prefix. It deliberately does NOT search arbitrary prose
    for a coincidental number, so disclaimers such as ``"204 is not justified"``
    parse to None (unscoreable) rather than a false match.
    """

    if value is None:
        return None
    v = value.strip()
    if len(v) >= 2 and v[0] == "$" and v[-1] == "$":
        v = v[1:-1].strip()
    v = _ANSWER_PREFIX_RE.sub("", v).strip()
    v = v.lstrip("=").strip().rstrip(".").strip()
    if not _INT_ANSWER_RE.fullmatch(v):
        return None
    # Parse the accepted ``digits`` / ``digits.0`` syntax as an arbitrary-precision
    # int directly. Never round-trip through ``float()``: a very long digit string
    # (e.g. a hostile 1000-digit boxed answer) overflows to ``inf`` and raises
    # ``OverflowError``; because scoring happens outside the per-run typed-failure
    # boundary, that would abort the whole threaded batch rather than fail one cell.
    if "." in v:
        v = v.split(".", 1)[0]
    try:
        return int(v)
    except ValueError:  # Python also bounds conversion of very long digit strings.
        return None


def check_integer_answer(candidate: str | None, gold: str | None) -> Verdict:
    """Integer-normalized equality. None when either side is unscoreable."""

    if candidate is None or gold is None:
        return None
    gold_int = normalize_integer_answer(gold)
    candidate_int = normalize_integer_answer(candidate)
    if gold_int is None or candidate_int is None:
        return None
    return candidate_int == gold_int


class IntegerAnswerGrader:
    """Registry-facing grader for whole-number answers."""

    grader_id: ClassVar[str] = "integer_answer"
    protocol: ClassVar[str] = "apollo.integer_answer.v1"

    def extract(self, text: str | None) -> str | None:
        return extract_final_answer(text)

    def grade(self, candidate: str | None, gold: str | None) -> Verdict:
        return check_integer_answer(candidate, gold)


@register_scorer("integer_answer")
class IntegerAnswerScorer(Scorer):
    """The migrated Apollo integer-answer protocol, without numeric tolerance."""

    protocol = "apollo.integer_answer.v1"

    @property
    def name(self) -> str:
        return "integer_answer"

    def setup(self, config: dict) -> None:
        if config:
            raise ValueError("integer_answer has no configurable scoring overrides")

    def score(self, task, response) -> ScoreResult:
        predicted = extract_final_answer(
            None if response.answer is None else str(response.answer)
        )
        expected = None if task.ground_truth is None else str(task.ground_truth)
        verdict = check_integer_answer(predicted, expected)
        return ScoreResult(
            correct=verdict,
            score=None if verdict is None else float(verdict),
            expected=expected,
            predicted=predicted,
            rationale="No scoreable integer answer" if verdict is None else "Integer equality",
            metadata={"protocol": self.protocol, "verdict": verdict},
        )
