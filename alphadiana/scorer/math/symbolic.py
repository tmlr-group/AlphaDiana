"""Symbolic grading for answers that are expressions rather than plain numbers.

The comparison chain matches AlphaApollo v2's ``qwen_math``: normalization, exact
rational equality, tolerant numeric equality, and unordered tuple/``\\pm``
comparison are all tried first in :mod:`.equivalence`, and only a pair that
survives all of them reaches ``sympy.simplify`` here.

**LaTeX is translated locally rather than by ``latex2sympy2``.** That package
pins ``antlr4-python3-runtime==4.7.2`` while Hydra -- a base dependency of this
project since config composition landed -- requires ``4.9.*``. Installing it
makes every Hydra compose emit "ANTLR runtime and generated code versions
disagree". The subset translated below (fractions, roots, powers, common
functions, Greek letters, implicit multiplication) covers the answer forms these
benchmarks actually produce.

**Timeouts run in a subprocess, never via ``signal``.** ``signal.setitimer`` can
only be armed on the main thread, and evaluation drives cells from a thread pool,
so a signal-based guard raises ``ValueError`` in every worker; the bare ``except``
that v2 wrapped around it then reports a correct answer as wrong. Simplification
can also spin inside sympy's C-level loops where a Python-level flag would never
be checked. A separate process is the only guard that actually interrupts it.

The worker is a plain ``subprocess`` running a self-contained program, not a
``multiprocessing`` pool. ``spawn`` re-imports the parent's ``__main__`` in the
child, which fails outright when the host was started from stdin, ``-c``, or a
notebook, and drags any import-time side effect of the entry point into every
comparison. ``fork`` is worse here: the caller is a pool thread. A subprocess
depends on nothing but the interpreter, and is created per call so no management
thread outlives it. Startup is paid only when every cheap check has failed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any, ClassVar

from alphadiana.scorer.formal.base import Verdict
from alphadiana.scorer.math.equivalence import math_equal, normalize_final_answer
from alphadiana.scorer.math.extract import extract_final_answer
from alphadiana.scorer.math.latex import strip_string

__all__ = ["MathExpressionGrader", "check_math_expression", "latex_to_expression"]

DEFAULT_TIMEOUT_S = 10.0

_GREEK = (
    "alpha",
    "beta",
    "gamma",
    "delta",
    "epsilon",
    "zeta",
    "eta",
    "theta",
    "iota",
    "kappa",
    "lambda",
    "mu",
    "nu",
    "xi",
    "rho",
    "sigma",
    "tau",
    "phi",
    "chi",
    "psi",
    "omega",
    "pi",
)
_FUNCTIONS = (
    "arcsin",
    "arccos",
    "arctan",
    "sinh",
    "cosh",
    "tanh",
    "sin",
    "cos",
    "tan",
    "cot",
    "sec",
    "csc",
    "log",
    "ln",
    "exp",
    "min",
    "max",
    "gcd",
    "lcm",
)
_FRAC_RE = re.compile(r"\\frac\{([^{}]+)\}\{([^{}]+)\}")
_SQRT_INDEX_RE = re.compile(r"\\sqrt\[([^\]]+)\]\{([^{}]+)\}")
_SQRT_RE = re.compile(r"\\sqrt\{([^{}]+)\}")
_BINOM_RE = re.compile(r"\\d?binom\{([^{}]+)\}\{([^{}]+)\}")
_POWER_RE = re.compile(r"\^\{([^{}]+)\}")
_IMPLICIT_MUL = (
    (re.compile(r"(\d)\s*\("), r"\1*("),
    (re.compile(r"\)\s*(\d)"), r")*\1"),
    (re.compile(r"(\d)([A-Za-z_])"), r"\1*\2"),
)


def latex_to_expression(value: str) -> str:
    """Translate the LaTeX subset these benchmarks produce into sympy syntax.

    Runs to a fixed point because constructs nest: a ``\\frac`` inside a
    ``\\sqrt`` inside another ``\\frac`` needs several passes, and the innermost
    braces are matched first.
    """

    current = strip_string(value)
    for _ in range(12):
        previous = current
        current = _SQRT_INDEX_RE.sub(r"((\2)**(1/(\1)))", current)
        current = _SQRT_RE.sub(r"sqrt(\1)", current)
        current = _FRAC_RE.sub(r"((\1)/(\2))", current)
        current = _BINOM_RE.sub(r"binomial(\1,\2)", current)
        if current == previous:
            break
    current = _POWER_RE.sub(r"**(\1)", current)
    for old, new in (
        ("^", "**"),
        ("\\cdot", "*"),
        ("\\times", "*"),
        ("\\div", "/"),
        ("\\infty", "oo"),
    ):
        current = current.replace(old, new)
    for name in _FUNCTIONS + _GREEK:
        current = current.replace("\\" + name, name)
    current = current.replace("{", "(").replace("}", ")").replace("\\", "")
    current = re.sub(r"\bln\(", "log(", current)
    for pattern, replacement in _IMPLICIT_MUL:
        current = pattern.sub(replacement, current)
    return current


def _require_sympy() -> Any:
    try:
        import sympy
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise RuntimeError(
            "symbolic grading requires sympy; install AlphaDiana with `pip install -e '.[math]'`"
        ) from exc
    return sympy


# Self-contained: the child reads one JSON pair on stdin and prints one JSON
# verdict, so it needs nothing from this process beyond the interpreter.
_WORKER = """
import json, sys
try:
    import sympy
    from sympy.parsing.sympy_parser import parse_expr
    left, right = json.load(sys.stdin)
    equal = bool(sympy.simplify(parse_expr(left) - parse_expr(right)) == 0)
except Exception:
    equal = False
print(json.dumps(equal))
"""


def _symbolically_equal(left: str, right: str, *, timeout_s: float) -> bool | None:
    """Ask a disposable interpreter whether the difference simplifies to zero.

    Returns None only when the worker could not answer in time or died, which is
    unscoreable rather than unequal.
    """

    try:
        completed = subprocess.run(
            [sys.executable, "-c", _WORKER],
            input=json.dumps([left, right]),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if completed.returncode != 0:
        return None
    try:
        return bool(json.loads(completed.stdout))
    except (ValueError, TypeError):
        return None


def check_math_expression(
    candidate: str | None,
    gold: str | None,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> Verdict:
    """Compare two mathematical answers. None when the pair is unscoreable.

    A timeout yields ``None`` rather than ``False``: failing to prove equality
    within the budget is not evidence that the answer is wrong, and reporting it
    as wrong would silently understate the model. v2 returned ``False`` here only
    because it had to produce a float reward.
    """

    if candidate is None or gold is None:
        return None
    if not normalize_final_answer(candidate) or not normalize_final_answer(gold):
        return None
    if math_equal(candidate, gold):
        return True

    _require_sympy()
    return _symbolically_equal(
        latex_to_expression(candidate),
        latex_to_expression(gold),
        timeout_s=timeout_s,
    )


class MathExpressionGrader:
    """Registry-facing grader for expression-valued answers."""

    grader_id: ClassVar[str] = "math_expression"
    protocol: ClassVar[str] = "apollo.math_expression.v1"

    def extract(self, text: str | None) -> str | None:
        return extract_final_answer(text)

    def grade(self, candidate: str | None, gold: str | None) -> Verdict:
        return check_math_expression(candidate, gold)
