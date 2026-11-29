"""Versioned formal grading of prepared public tasks and private references.

These evaluator policies preserve the migrated Apollo protocol. Apollo online
self-checking and voting remain separate inference policies; they do not import
this formal evaluator package. Shared marker scanning belongs to Core.
"""

from alphadiana.scorer.formal.base import Grader, Verdict
from alphadiana.scorer.formal.declared import (
    declared_answer_key,
    declared_answers_equivalent,
    extract_declared_answer,
)
from alphadiana.scorer.math.equivalence import answers_equivalent, normalize_final_answer
from alphadiana.scorer.math.final_answer import extract_boxed_answer, extract_final_answer
from alphacore.text import scan_boxed, strip_presentation

__all__ = [
    "Grader",
    "Verdict",
    "answers_equivalent",
    "available_graders",
    "check_integer_answer",
    "check_exact_match",
    "declared_answer_key",
    "declared_answers_equivalent",
    "extract_boxed_answer",
    "extract_declared_answer",
    "extract_final_answer",
    "get_grader",
    "grade",
    "normalize_final_answer",
    "normalize_integer_answer",
    "register_grader",
    "require_offline_grader",
    "scan_boxed",
    "strip_presentation",
]


def __getattr__(name: str):
    # Optional grader implementations are loaded only when requested.
    from importlib import import_module

    if name in {"check_integer_answer", "normalize_integer_answer"}:
        module = "alphadiana.scorer.integer"
    elif name == "check_exact_match":
        module = "alphadiana.scorer.formal.exact"
    elif name in {
        "available_graders",
        "get_grader",
        "grade",
        "register_grader",
        "require_offline_grader",
    }:
        module = "alphadiana.scorer.formal.registry"
    else:
        raise AttributeError(name)
    return getattr(import_module(module), name)
