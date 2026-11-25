"""Find the answer a mathematical solution puts forward.

Two decisions, in this order. First *where* to look, because a model says more
than it means:

1. if the text contains ``</think>``, only what follows the last one is
   considered -- a reasoning block is where candidate values go to be rejected,
   so a box inside it must never beat a real answer after it;
2. if that region contains a closed ``<answer>...</answer>``, only the last such
   block is considered, because the model told us exactly where its answer is.

Then *what* to look for inside that span, layered most-reliable first because
each later layer is a guess:

1. the last balanced ``\\boxed{...}`` -- what the prompt asks for by name, so it
   is the most deliberate signal a model can leave;
2. a ``#### 204`` line, the GSM8K convention;
3. a JSON object the span ends with, carrying ``final_answer`` or ``answer``;
4. an explicit "answer is / = / :" statement near the end;
5. a trailing line that is nothing but a small integer.

Layer 3 outranks 4 and 5 because a keyed JSON object is a structured declaration
while those two are guesses at prose: a solver that imitated a sibling role's
JSON contract writes its working into the same object, and its ``reasoning``
string ending "so the answer is 12" must not outvote ``"final_answer": 277``
beside it. Promoting it is safe only because the parse is strict -- see
``text.json_tail_answer`` -- where layers 4 and 5 are deliberately loose.

Layers 4 and 5 are confined to the conclusion of the span so a number mentioned
mid-reasoning, or a year like 2026, is never mistaken for the result.

The span rules and the JSON parse are marker scanning, not mathematics, so they
live in ``alphacore.text`` with the boxed scan; this module only decides the order
they are applied in and how a match becomes a mathematical value.

Nothing here judges correctness: it reports only what the model stated.
"""

from __future__ import annotations

import re

from alphacore.text import normalize_latex
from alphacore.text import (
    BOXED_MARKER,
    after_thinking,
    answer_block,
    json_tail_answer,
    scan_boxed,
    strip_presentation,
    tail,
)

__all__ = ["extract_boxed_answer", "extract_final_answer"]

# How much of the conclusion the guessing layers may look at.
_TAIL_CHARS = 600
_GSM8K_RE = re.compile(r"####\s*(-?[0-9.,]+)")
# Bounded on purpose. ``text.ANSWER_STATEMENT_RE`` captures the rest of the line,
# which is right for a declared answer but wrong here: in "answer is 7 ... but
# actually the answer is 42" it matches once and swallows both, so the later and
# more likely value never wins. Capturing just the number lets the last one win.
_ANSWER_STMT_RE = re.compile(
    r"(?:final\s+answer|answer)\s*(?:is|=|:)?\s*\$?\s*([+-]?\d{1,3})\b",
    re.IGNORECASE,
)
_ANSWER_HEADING_RE = re.compile(r"(?:final\s+answer|answer)\s*:\s*", re.IGNORECASE)
_INTEGER_TOKEN_RE = re.compile(r"(?<!\d)[+-]?\d+(?!\d)")
# A line that is nothing but a small integer, after emphasis is stripped -- the
# strongest no-box signal a model leaves.
_STANDALONE_INT_RE = re.compile(r"[+-]?\d{1,3}")


def extract_boxed_answer(text: str | None) -> str | None:
    """Return the last balanced ``\\boxed{...}`` content, normalized, or None.

    Unscoped on purpose: this reports what the text contains. Deciding which part
    of a response is allowed to hold the answer is ``extract_final_answer``'s
    job, and callers that want the raw marker still get it.
    """

    boxed = scan_boxed(text)
    return None if boxed is None else normalize_latex(boxed).strip()


def extract_final_answer(text: str | None) -> str | None:
    """Best-effort scoreable answer from a full solution.

    Narrows to the span the model actually stands behind -- after the last
    ``</think>``, then inside the last ``<answer>`` block if there is one -- and
    applies the layered search there. An ``<answer>`` block that holds nothing
    scoreable yields None rather than a value from the surrounding text: the
    model pointed at the block, and second-guessing it would score a number it
    chose not to put forward.
    """

    if not text:
        return None
    visible = after_thinking(text)
    block = answer_block(visible)
    return _search_span(visible if block is None else block)


def _search_span(span: str) -> str | None:
    """Apply the layered search to the region that may hold the answer."""

    boxed = extract_boxed_answer(span)
    if boxed is not None:
        return boxed

    conclusion = tail(span, _TAIL_CHARS)

    gsm8k = _GSM8K_RE.findall(conclusion)
    if gsm8k:
        return gsm8k[-1].replace(",", "").replace("$", "")

    # Ahead of the prose layers: a keyed object is a declaration, and the working
    # a solver writes into the same object must not outvote the key it declared.
    declared = _from_json_tail(span)
    if declared is not None:
        return declared

    statements = list(_ANSWER_STMT_RE.finditer(conclusion))
    if statements:
        return statements[-1].group(1)

    headings = list(_ANSWER_HEADING_RE.finditer(conclusion))
    if headings:
        section = conclusion[headings[-1].end() : headings[-1].end() + 200]
        integer = _INTEGER_TOKEN_RE.search(section)
        if integer:
            return integer.group(0)

    for line in reversed(conclusion.splitlines()):
        stripped = strip_presentation(line)
        if not stripped:
            continue
        if _STANDALONE_INT_RE.fullmatch(stripped):
            return stripped

    return None


def _from_json_tail(span: str) -> str | None:
    """Read the answer out of a JSON object the span ends with, or None.

    The model imitated a JSON contract it saw in its context rather than writing
    a conclusion; the key it filled in is still a declaration. The value is prose
    to us, so a boxed value inside it is unwrapped and presentation is stripped,
    exactly as the earlier layers do.
    """

    declared = json_tail_answer(span)
    if declared is None:
        return None
    if BOXED_MARKER in declared:
        boxed = extract_boxed_answer(declared)
        if boxed is not None:
            return boxed
    return strip_presentation(declared) or None
