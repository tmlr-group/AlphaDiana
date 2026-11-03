"""Normalize the LaTeX a model writes into something comparable.

Models express the same value many ways: ``\\frac12`` and ``\\frac{1}{2}``,
``\\sqrt3`` and ``\\sqrt{3}``, ``204^{\\circ}`` and ``204``, ``\\tfrac`` and
``\\frac``. None of those differences are mathematical, so they are removed
before any comparison. Ported from AlphaApollo v2's ``qwen_math`` normalizer.

``normalize_latex`` is the light pass used when presenting an extracted answer;
``strip_string`` is the aggressive pass used only for comparison, because it
also deletes units and whitespace and would make a stored answer unreadable.
"""

from __future__ import annotations

import re

from alphacore.text import normalize_latex

__all__ = ["fix_fracs", "fix_sqrt", "normalize_latex", "strip_string"]

_TEXT_WRAPPER_RE = re.compile(r"\\(?:text|mbox)\{(.*?)\}")
_DEGREES_RE = re.compile(r"\s*degrees", re.IGNORECASE)
# Units seen in MATH-style answers. Deliberately a short, explicit list: a
# greedy rule would eat parts of a real symbolic answer.
_UNIT_RES = (
    re.compile(r"\s*inches\^2", re.IGNORECASE),
    re.compile(r"\s*square\s+inches", re.IGNORECASE),
    re.compile(r"\s*inches", re.IGNORECASE),
    re.compile(r"\s*cm\^2", re.IGNORECASE),
    re.compile(r"\s*cm\b", re.IGNORECASE),
)


def fix_fracs(value: str) -> str:
    """Give every ``\\frac`` explicit braces: ``\\frac12`` -> ``\\frac{1}{2}``.

    Returns the input unchanged when a fragment is too short to disambiguate,
    rather than guessing at a reading the model did not write.
    """

    parts = value.split("\\frac")
    if len(parts) == 1:
        return value
    rebuilt = parts[0]
    for part in parts[1:]:
        rebuilt += "\\frac"
        if part.startswith("{"):
            rebuilt += part
            continue
        if len(part) < 2:
            return value
        numerator, second, rest = part[0], part[1], part[2:]
        if second == "{":
            rebuilt += "{" + numerator + "}" + second + rest
        else:
            rebuilt += "{" + numerator + "}{" + second + "}" + rest
    return rebuilt


def fix_sqrt(value: str) -> str:
    """Give every ``\\sqrt`` explicit braces: ``\\sqrt3`` -> ``\\sqrt{3}``."""

    return re.sub(r"\\sqrt(\w+)", r"\\sqrt{\1}", value)


def strip_string(value: str) -> str:
    """Aggressively normalize for comparison only.

    Removes units, degree marks, percent signs, spacing commands, and all
    whitespace, then repairs fraction and root bracing. The result is meant to
    be compared, never displayed.
    """

    current = str(value).strip()
    current = _TEXT_WRAPPER_RE.sub(r"\1", current)
    for token in ("^{\\circ}", "\\circ", "°", "\\%", "%"):
        current = current.replace(token, "")
    current = _DEGREES_RE.sub("", current)
    for unit in _UNIT_RES:
        current = unit.sub("", current)
    current = current.replace("\n", "")
    if current.endswith("."):
        current = current[:-1]
    for old, new in (
        ("\\!", ""),
        ("\\ ", " "),
        ("\\\\", "\\"),
        ("tfrac", "frac"),
        ("dfrac", "frac"),
        ("\\left", ""),
        ("\\right", ""),
        ("$", ""),
        ("\u200b", ""),
        (" ", ""),
    ):
        current = current.replace(old, new)
    current = fix_fracs(current)
    current = fix_sqrt(current)
    return current.strip()
