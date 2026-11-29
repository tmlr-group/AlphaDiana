from __future__ import annotations

from pathlib import Path

import pytest

from alphadiana.scorer.math import symbolic

pytest.importorskip("sympy")


def test_numerically_equal_forms_agree_without_sympy(monkeypatch: pytest.MonkeyPatch) -> None:
    # The cheap rational path must answer before any process is started.
    def forbidden(*_args, **_kwargs):
        raise AssertionError("cheap equality path should not reach the worker pool")

    monkeypatch.setattr(symbolic, "_symbolically_equal", forbidden)

    assert symbolic.check_math_expression("204", "204.0") is True
    assert symbolic.check_math_expression("\\frac{408}{2}", "204") is True


def test_symbolic_equality_is_recognized() -> None:
    assert symbolic.check_math_expression("(x + 1)**2", "x**2 + 2*x + 1") is True
    assert symbolic.check_math_expression("x + 1", "x + 2") is False


def test_unscoreable_pairs_are_none() -> None:
    assert symbolic.check_math_expression(None, "204") is None
    assert symbolic.check_math_expression("204", None) is None
    assert symbolic.check_math_expression("   ", "204") is None


def test_a_timeout_reports_unscoreable_rather_than_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    """A budget overrun is not evidence the answer is wrong.

    v2 returned False here because it had to produce a float reward; reporting a
    correct answer as incorrect silently understates the model, so this path
    yields None instead.
    """

    import subprocess

    def timing_out(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="python", timeout=0.01)

    monkeypatch.setattr(symbolic.subprocess, "run", timing_out)

    assert symbolic.check_math_expression("(x + 1)**2", "x**3", timeout_s=0.01) is None


def test_a_dead_worker_does_not_abort_the_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Crashed:
        returncode = 1
        stdout = ""

    monkeypatch.setattr(symbolic.subprocess, "run", lambda *a, **k: _Crashed())

    assert symbolic.check_math_expression("(x + 1)**2", "x**3") is None


def test_the_worker_needs_nothing_from_the_parent_process() -> None:
    """The child must not re-import the caller's ``__main__``.

    ``multiprocessing`` spawn does, which fails outright when the host was
    started from stdin, ``-c``, or a notebook, and drags any import-time side
    effect of the entry point into every comparison.
    """

    import ast

    source = (symbolic.__file__ or "").replace(".pyc", ".py")
    tree = ast.parse(Path(source).read_text(encoding="utf-8"))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}

    assert "multiprocessing" not in imported
    assert "concurrent.futures" not in imported
    assert "subprocess" in imported


def test_timeout_guard_does_not_use_signal() -> None:
    """Evaluation drives cells from a thread pool.

    ``signal.setitimer`` can only be armed on the main thread, so a signal-based
    guard raises in every worker and the usual bare ``except`` around it reports
    correct answers as wrong. The guard must stay process-based.
    """

    source = (symbolic.__file__ or "").replace(".pyc", ".py")
    assert "import signal" not in open(source, encoding="utf-8").read()


@pytest.mark.parametrize(
    ("candidate", "gold"),
    [
        ("sin(x)**2+cos(x)**2", "1"),
        ("log(E)", "1"),
        ("binomial(5,2)", "10"),
        ("Rational(1,2)+Rational(1,2)", "1"),
        ("Abs(-x)", "Abs(x)"),
        ("gamma(5)", "24"),
        ("f(x)+f(x)", "2*f(x)"),
        (r"\frac{\sqrt{8}}{2}", r"\sqrt{2}"),
        (r"\sin(x)^2+\cos(x)^2", "1"),
        ("pi+pi", "2*pi"),
        ("I**2", "-1"),
    ],
)
def test_guarded_parser_preserves_mathematical_expressions(candidate, gold):
    assert symbolic.check_math_expression(candidate, gold) is True


@pytest.mark.parametrize(
    "expression",
    [
        "().__class__.__bases__",
        "x.__class__",
        "x[0]",
        "(lambda: 1)()",
        "[x for x in (1,2)]",
        "1 if x else 0",
        "__import__('os')",
        "Symbol('__import__(\"os\")')",
        "sympify('__import__(\"os\")')",
        "Integer('1')",
        "Rational(1,2,evaluate=False)",
        "Function('f')(x)",
        "f(*x)",
        "f(**x)",
        "f(x, **{})",
        "x + True",
    ],
)
def test_programming_syntax_is_explicitly_unscoreable(expression):
    assert symbolic._symbolically_equal(expression, "0", timeout_s=10) is None


def test_owned_file_canary_cannot_be_written(tmp_path):
    canary = tmp_path / "owned-symbolic-canary"
    expression = f"__import__('pathlib').Path({str(canary)!r}).write_text('owned')"
    assert symbolic._symbolically_equal(expression, "0", timeout_s=10) is None
    assert symbolic.check_math_expression(expression, "0") is None
    assert not canary.exists()


def test_actual_worker_time_limit_is_independent_of_the_calling_thread():
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            symbolic.check_math_expression, "(x+1)**2", "x**3", timeout_s=0.000001
        )
        assert future.result(timeout=5) is None
