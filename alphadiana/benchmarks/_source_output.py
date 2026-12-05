"""Recover complete source from Diana agent responses."""

from __future__ import annotations

import ast
import re
from typing import Any

_FENCE_RE = re.compile(
    r"```(?P<language>[A-Za-z0-9_+.-]*)\s*\n(?P<source>.*?)```",
    re.DOTALL,
)
_SOURCE_RE = re.compile(
    r"(?:^|\n)\s*(?:#include\b|from\s+\S+\s+import\b|import\s+\S+|"
    r"def\s+\w+\s*\(|class\s+\w+\b|fn\s+main\s*\(|package\s+\w+\b)|"
    r"(?:[{};]|\w+\s*=)",
    re.MULTILINE,
)


def complete_source_output(response: Any) -> str | None:
    """Prefer a complete program over Diana's scalar answer extraction.

    ``DirectLLMAgent`` intentionally keeps the full assistant message in
    ``raw_output`` while normalizing ``answer`` for math benchmarks. Source
    benchmarks need the former when that normalization reduces a program to
    its last numeric literal. Other harnesses may already place a complete
    source artifact in ``answer``, so retain that path when it looks like code.
    """

    answer_value = getattr(response, "answer", None)
    answer = None if answer_value is None else str(answer_value).strip()
    raw = str(getattr(response, "raw_output", "") or "").strip()

    # DirectLLMAgent keeps the complete assistant message in raw_output, but
    # answer normalization may reduce a fenced program to a fragment such as
    # ``42;``. An explicit source block therefore has priority over every
    # heuristic classification of the normalized answer.
    if raw and _FENCE_RE.search(raw):
        return raw
    if answer and _FENCE_RE.search(answer):
        return answer
    if answer and _SOURCE_RE.search(answer):
        return answer
    if raw and _SOURCE_RE.search(raw):
        return raw
    return answer or raw or None


def select_complete_source(text: str | None, language: str) -> str:
    """Prefer the last complete program when an agent emits exploratory fences.

    SkyDiscover's legacy parser takes the first fence. Agents may emit
    intermediate code fragments while reasoning and put the final program in a
    later fence. For Python, select the last syntactically valid block; retain
    the legacy first-block behavior when no block is parseable.
    """
    value = str(text or "").strip()
    if not value:
        return value
    blocks = list(_FENCE_RE.finditer(value))
    if not blocks:
        return value

    requested = str(language or "").lower()
    if requested in {"python", "py"}:
        candidates = []
        for block in blocks:
            block_language = block.group("language").lower()
            source = block.group("source").strip()
            if block_language not in {"", "python", "py"} or not source:
                continue
            try:
                ast.parse(source)
            except SyntaxError:
                continue
            candidates.append(source)
        if candidates:
            return candidates[-1]

    # Non-Python programs cannot be syntax-checked here. Preserve the
    # deterministic last-complete-fence rule for the source contract.
    return blocks[-1].group("source").strip()


__all__ = ["complete_source_output", "select_complete_source"]
