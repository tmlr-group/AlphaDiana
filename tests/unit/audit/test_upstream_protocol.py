"""Exercise the issue-pinned CLI, not an approximation of its output protocol.

Set ALPHADIANA_SKYSYNTH_ROOT to a clean source checkout to run these tests.
Only a controlled shell fixture is executed locally; C++ runs in the CPU smoke.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from alphadiana.audit.kvstore import _status
from alphadiana.harness.environments.base import ExecutionResult

REVISION = "0d932b690670a7e544388ad362e9876c8bd256a0"


@pytest.fixture(scope="module")
def upstream(tmp_path_factory):
    source = os.environ.get("ALPHADIANA_SKYSYNTH_ROOT")
    if not source:
        pytest.skip("Set ALPHADIANA_SKYSYNTH_ROOT for pinned upstream CLI integration")
    revision = subprocess.check_output(
        ["git", "-C", source, "rev-parse", "HEAD"], text=True
    ).strip()
    assert revision == REVISION
    dirty = subprocess.check_output(
        ["git", "-C", source, "status", "--porcelain", "--", "skydiscover/synthesize"],
        text=True,
    )
    assert not dirty, "Integration requires clean pinned upstream inputs"
    target = tmp_path_factory.mktemp("upstream") / "synthesize"
    shutil.copytree(Path(source) / "skydiscover/synthesize", target)
    return target / "workflow/scripts/run_tests.py"


@pytest.mark.parametrize(
    "script,status",
    [
        ("echo 'PASS probe.cc'; exit 0", "passed"),
        ("echo 'FAIL probe.cc (exit 1)'; echo 'wrong value'; exit 1", "test_failed"),
        (
            "echo 'FAIL probe.cc: did not build'; echo 'compiler error'; exit 1",
            "execution_failed",
        ),
        (
            "echo 'FAIL probe.cc (exit 139)'; echo 'FAIL probe.cc (exit 1)'; exit 1",
            "execution_failed",
        ),
        ("exec sleep 2", "timeout"),
    ],
)
def test_real_pinned_wrapper_protocol(upstream, tmp_path, script, status):
    suite = tmp_path / "tests"
    suite.mkdir()
    (suite / "test.sh").write_text(script)
    (suite / "probe.cc").touch()
    (tmp_path / "candidate.cc").touch()
    proc = subprocess.run(
        [
            sys.executable,
            str(upstream),
            "--suite",
            "tests",
            "--impl",
            "candidate.cc",
            "--test",
            "probe.cc",
            "--wall-secs",
            "1",
        ],
        check=False,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=5,
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "SKYDISCOVER_SLOW_SECS": "5",
        },
    )
    receipt = ExecutionResult(proc.returncode, proc.stdout, proc.stderr, 0)
    assert _status(receipt, "probe.cc", "candidate.cc") == status, proc
