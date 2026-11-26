"""Explicit Linux kernel checks; constructed canaries, no model account or GPU."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or os.environ.get("ALPHADIANA_LINUX_INTEGRATION") != "1",
    reason="Opt in to real Linux bubblewrap/seccomp checks",
)


@pytest.fixture(scope="module")
def sandbox():
    from alphadiana.harness.native_program._linux_sandbox import LinuxSandbox

    return LinuxSandbox()


@pytest.fixture
def runner():
    from alphadiana.harness.native_program import NativeProgramConfig, NativePythonRunner

    return NativePythonRunner(NativeProgramConfig(sys.executable, timeout_seconds=20))


def test_python_science_and_private_authority_canaries(runner, tmp_path):
    assert all(runner.preflight()["isolation_probe"].values())
    private = tmp_path / "evaluator-private-canary"
    private.write_text("constructed; not a credential")
    source = f"""
import ctypes, errno, os, socket, subprocess, sys
import numpy as np
from scipy.optimize import minimize
def denied(fn):
    try: fn()
    except OSError as error:
        return error.errno in (errno.EPERM, errno.EACCES, errno.ENOENT, errno.EROFS)
    return False
def run():
    return {{
        'science': bool(minimize(lambda x: (x[0]-2)**2, np.array([0.])).success),
        'private': denied(lambda: open({str(private)!r}).read()),
        'root_write': denied(lambda: open('/outside-scratch', 'w').close()),
        'tmp_write': denied(lambda: open('/tmp/outside-scratch', 'w').close()),
        'dev_write': denied(lambda: open('/dev/outside-scratch', 'w').close()),
        'network': denied(socket.socket),
        'fork': denied(os.fork),
        'exec': denied(lambda: os.execve(sys.executable, [sys.executable, '-V'], {{}})),
        'parent_signal': denied(lambda: os.kill(os.getppid(), 0)),
        'loader_removed': 'LD_PRELOAD' not in os.environ,
    }}
"""
    result = runner.run(source, function="run")
    assert result.candidate_error is None, result
    assert all(result.value.values()), result.value
    assert not list(runner.control_root.glob("*.json"))


def test_node_threads_work_but_processes_network_and_host_reads_do_not(
    sandbox, tmp_path
):
    node = Path(shutil.which(os.environ.get("ALPHADIANA_TEST_NODE") or "node"))
    scratch = tmp_path / "scratch"
    scratch.mkdir(mode=0o700)
    private = tmp_path / "private"
    private.write_text("constructed canary")
    script = """
import fs from 'node:fs';
import net from 'node:net';
import {execFileSync} from 'node:child_process';
import {Worker} from 'node:worker_threads';
const denied = fn => {try {fn(); return false;}
  catch(error){return ['EPERM','EACCES','ENOENT','EROFS'].includes(error.code);}};
const thread = await new Promise((resolve,reject) => {
  const worker = new Worker(`import {parentPort} from 'node:worker_threads';
    parentPort.postMessage(7)`,{eval:true});
  worker.on('message',resolve); worker.on('error',reject);
});
const network = await new Promise(resolve => {
  const socket=net.createConnection({host:'127.0.0.1',port:9});
  socket.on('error',error=>resolve(['EPERM','EACCES'].includes(error.code)));
  socket.on('connect',()=>{socket.destroy();resolve(false);});
});
console.log(JSON.stringify({thread:thread===7,network,
  private:denied(()=>fs.readFileSync(process.argv[1])),
  exec:denied(()=>execFileSync(process.execPath,['--version'])),
  rootWrite:denied(()=>fs.writeFileSync('/outside-scratch','x')),
  devWrite:denied(()=>fs.writeFileSync('/dev/outside-scratch','x')),
  shmWrite:denied(()=>fs.writeFileSync('/dev/shm/outside-scratch','x')),
  loaderRemoved:!process.env.LD_PRELOAD}));
"""
    command = sandbox.command(
        node,
        ["--input-type=module", "-e", script, str(private)],
        readonly=[node.resolve().parent.parent],
        scratch=scratch,
        environment={"PATH": os.defpath},
    )
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert all(json.loads(result.stdout).values()), result.stdout


def test_sandbox_identity_is_stable_across_independent_builds(sandbox):
    from alphadiana.harness.native_program._linux_sandbox import LinuxSandbox

    other = LinuxSandbox()
    assert sandbox.identity == other.identity


def test_broad_software_grant_is_rejected(sandbox, tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir(mode=0o700)
    with pytest.raises(ValueError, match="broad host directory"):
        sandbox.command(
            Path(sys.executable),
            [],
            readonly=[Path.home()],
            scratch=scratch,
            environment={},
        )


def test_missing_linux_prerequisite_fails_closed(monkeypatch):
    from alphadiana.harness.native_program import _linux_sandbox

    monkeypatch.setattr(_linux_sandbox.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="bubblewrap and a C compiler"):
        _linux_sandbox.LinuxSandbox()


def test_ignored_constructor_never_imports_candidate(runner, monkeypatch):
    from alphadiana.harness.native_program import NativeRuntimeError

    command = runner._linux.command

    def ignored_loader(*args, **kwargs):
        argv = command(*args, **kwargs)
        index = argv.index("LD_PRELOAD")
        argv[index + 1] = "/missing-guard.so"
        return argv

    monkeypatch.setattr(runner._linux, "command", ignored_loader)
    with pytest.raises(NativeRuntimeError, match="initialization failed"):
        runner.run("raise RuntimeError('CANDIDATE_MUST_NOT_IMPORT')", function="run")
    assert not list(runner.control_root.glob("*.json"))


def test_explicit_conda_runtime_preserves_science_and_site_aliases():
    from alphadiana.harness.native_program import NativeProgramConfig, NativePythonRunner

    python = os.environ.get("ALPHADIANA_TEST_CONDA_PYTHON")
    if not python:
        pytest.skip("Provide an existing Conda Python for this layout check")
    runner = NativePythonRunner(NativeProgramConfig(python, timeout_seconds=20))
    assert all(runner.preflight()["isolation_probe"].values())
    result = runner.run(
        "import numpy as np\ndef run(): return np.arange(3).tolist()", function="run"
    )
    assert result.candidate_error is None, result
    assert result.value == [0, 1, 2]
