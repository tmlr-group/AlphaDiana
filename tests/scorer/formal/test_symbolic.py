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
