"""Opt-in real macOS qualification; never starts Docker or calls a model.

Set DIANA_ALE_NATIVE_CONFIG to the prepared profile JSON and DYLD_LIBRARY_PATH
when the optional ALE Cairo dependency is task-local.
"""

import json
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.ale.ale_native import NativeALEProfile
from alphadiana.benchmarks.ale.ale_native.process import run_owned
from alphadiana.benchmarks.ale.ale_native.worker import evaluate, judge_output

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or not os.environ.get("DIANA_ALE_NATIVE_CONFIG"),
    reason="requires explicit prepared native Mac ALE profile",
)


@pytest.fixture
def profile():
    return NativeALEProfile(
        json.loads(Path(os.environ["DIANA_ALE_NATIVE_CONFIG"]).read_text())
    )


@pytest.fixture
def golden(profile):
    with zipfile.ZipFile(profile.archive) as bundle:
        return tuple(
            bundle.read(f"ahc027//example_{name}.txt").decode()
            for name in ("input", "output")
        )


def test_official_example_tester_visualizer_exact_parity(profile, golden, tmp_path):
    inputs, outputs = golden
    result = judge_output(
        profile.tools["tester"], inputs, outputs, trusted_root=tmp_path / "trusted"
    )
    assert result[0].value == "ACCEPTED"
    assert result[1] == 3302174
    (tmp_path / "input").write_text(inputs)
    (tmp_path / "output").write_text(outputs)
    visualizer = run_owned(
        [str(profile.tools["vis"]), str(tmp_path / "input"), str(tmp_path / "output")],
        cwd=tmp_path,
        control_root=tmp_path / "trusted",
        timeout=10,
    )
    assert visualizer.stdout.strip() == "Score = 3302174"
    assert not list((tmp_path / "trusted").glob("*.json"))


@pytest.mark.parametrize(
    "source,expected",
    [
        ("print('R')", "WRONG_ANSWER"),
        ("while True: pass", "TIME_LIMIT_EXCEEDED"),
        (
            "import time\nx = bytearray(200 * 1024 * 1024)\ntime.sleep(0.2)\nprint('R')",
            "MEMORY_LIMIT_EXCEEDED",
        ),
        ("raise ValueError('failure')", "RUNTIME_ERROR"),
        ("def broken(:", "COMPILATION_ERROR"),
    ],
)
def test_real_candidate_failures_and_cleanup(
    profile, golden, tmp_path, source, expected
):
    # Deliberately smaller limits qualify enforcement; these are not ALE scores.
    problem = SimpleNamespace(
        constraints=SimpleNamespace(time_limit=0.3, memory_limit=64 * 1024**2)
    )
    cases = evaluate(
        source,
        [golden[0]],
        profile=profile,
        problem=problem,
        control_root=tmp_path / "candidate",
        trusted_root=tmp_path / "trusted",
    )
    assert cases[0].judge_result.value == expected
    assert cases[0].absolute_score == 0
    assert not list(tmp_path.rglob("*.json"))


def test_candidate_cannot_read_judge_owned_inputs(profile, golden, tmp_path):
    secret = tmp_path / "private-input"
    secret.write_text(golden[0])
    source = f"open({str(secret)!r}).read()"
    problem = SimpleNamespace(
        constraints=SimpleNamespace(time_limit=2.0, memory_limit=1024**3)
    )
    cases = evaluate(
        source,
        [golden[0]],
        profile=profile,
        problem=problem,
        control_root=tmp_path / "candidate",
        trusted_root=tmp_path / "trusted",
    )
    assert cases[0].judge_result.value == "RUNTIME_ERROR"
    assert not list(tmp_path.rglob("*.json"))


def test_trusted_worker_timeout_cleans_owned_identity_only(tmp_path):
    import subprocess

    peer = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(30)"])
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            run_owned(
                [sys.executable, "-I", "-c", "import time; time.sleep(30)"],
                control_root=tmp_path / "trusted",
                timeout=0.2,
            )
        assert peer.poll() is None
        assert not list((tmp_path / "trusted").glob("*.json"))
    finally:
        peer.kill()
        peer.wait(timeout=5)
