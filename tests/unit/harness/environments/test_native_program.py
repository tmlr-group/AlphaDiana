"""Real native isolation checks with synthetic code and non-secret canaries."""

import errno
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

psutil = pytest.importorskip("psutil")

from alphadiana.harness.native_program.program import (  # noqa: E402
    NativeProgramConfig,
    NativeProgramSession,
    NativePythonRunner,
    NativeRuntimeError,
    _CandidateFailure,
    _environment,
    _profile,
    _scratch_usage,
    cleanup_native_processes,
)

_HIDDEN_FILE_ERRNOS = (errno.EPERM, errno.EACCES) + (
    (errno.ENOENT,) if sys.platform == "linux" else ()
)
_READONLY_WRITE_ERRNOS = _HIDDEN_FILE_ERRNOS + (
    (errno.EROFS,) if sys.platform == "linux" else ()
)


def test_public_api_exports_the_single_runtime_implementation():
    from alphadiana.harness import native_program as native_runtime
    from alphadiana.harness.native_program import program

    for name in native_runtime.__all__:
        assert getattr(native_runtime, name) is getattr(program, name)


def test_missing_pth_directory_is_ignored_without_granting_source_paths(tmp_path):
    environment = tmp_path / "environment"
    executable = environment / "bin/python"
    executable.parent.mkdir(parents=True)
    executable.symlink_to(Path(sys.executable).resolve())
    site = environment / "lib/python-test/site-packages"
    site.mkdir(parents=True)
    missing = tmp_path / "removed-runtime/site-packages"
    source = tmp_path / "checkout"
    source.mkdir()
    (site / "old-layout.pth").write_text(f"{missing}\n{source}\n")

    runner = NativePythonRunner(NativeProgramConfig(str(executable)))
    try:
        assert runner.site_packages == [site]
    finally:
        runner.close()


def test_owned_process_mechanisms_are_core_functions_with_diana_contracts(tmp_path):
    from alphacore import process as core
    from alphadiana.harness.native_program import program

    assert program._register_process.func is core.register_process
    assert program._read_process_record.func is core.read_process_record
    assert program._stop_process.func is core.stop_process
    assert program._sync_directory is core.sync_directory
    assert program._register_process.keywords["schema"] == "alphadiana.native-process.v1"
    with pytest.raises(NativeRuntimeError, match="absolute private path"):
        cleanup_native_processes(Path("relative-registry"))


@pytest.mark.parametrize(
    "encoded", [b"NaN", b"Infinity", b"-Infinity", b'{"x":[1e999]}']
)
def test_json_protocol_rejects_nonfinite_values(encoded):
    from alphadiana.harness.native_program._json import _json_value

    with pytest.raises(ValueError, match="non-finite"):
        _json_value(encoded)


def test_json_protocol_depth_limit_is_preserved():
    from alphadiana.harness.native_program._json import _json_value

    accepted = b"[" * 64 + b"0" + b"]" * 64
    assert _json_value(accepted) is not None
    with pytest.raises(ValueError, match="protocol depth"):
        _json_value(b"[" + accepted + b"]")


@pytest.mark.parametrize("error_type", [_CandidateFailure, NativeRuntimeError])
def test_latched_watchdog_cause_wins_when_process_exit_races_selector(
    monkeypatch, error_type
):
    from alphadiana.harness.native_program import program

    class EmptySelector:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def register(self, *_):
            pass

        def select(self, _timeout):
            return []

    session = object.__new__(NativeProgramSession)
    session._deadline = time.monotonic() + 5
    session._stdout = bytearray()
    session._stderr = bytearray()
    session._safety_error = None
    error = error_type("latched resource guard")

    def exited():
        session._safety_error = error
        return 0

    session._process = SimpleNamespace(stdout=None, stderr=None, poll=exited)
    monkeypatch.setattr(program.selectors, "DefaultSelector", EmptySelector)
    with pytest.raises(error_type) as observed:
        session._exchange(b"", 5)
    assert observed.value is error


def test_linux_sandbox_close_releases_only_its_owned_guard(tmp_path):
    from alphadiana.harness.native_program._linux_sandbox import LinuxSandbox

    unrelated = tmp_path / "unrelated"
    unrelated.write_text("preserve")
    temporary = tempfile.TemporaryDirectory(dir=tmp_path)
    guard_root = Path(temporary.name)
    sandbox = object.__new__(LinuxSandbox)
    sandbox._temporary = temporary
    sandbox._closed = False
    sandbox.close()
    sandbox.close()
    assert not guard_root.exists()
    assert unrelated.read_text() == "preserve"
    with pytest.raises(RuntimeError, match="sandbox is closed"):
        _ = sandbox.identity


def test_runner_close_waits_for_initializing_session_before_releasing_owner(
    tmp_path, monkeypatch
):
    from alphadiana.harness.native_program import program

    initializing, finish_initialization = threading.Event(), threading.Event()
    close_started, close_finished = threading.Event(), threading.Event()
    created, returned, errors = [], [], []
    owned = object.__new__(NativePythonRunner)
    owned._closed = False
    owned._resources_released = False
    owned._lifecycle_lock = threading.RLock()
    owned._sessions = set()
    owned._linux = None
    owned._control_temporary = tempfile.TemporaryDirectory(dir=tmp_path)
    control_root = Path(owned._control_temporary.name)

    class InitializingSession:
        def __init__(self, owner, *_):
            self._owner = owner
            self._released = False
            created.append(self)
            initializing.set()
            if not finish_initialization.wait(5):
                raise AssertionError("Constructed initialization was not released")

        def close(self):
            self._released = True
            self._owner._sessions.discard(self)

    def start():
        try:
            returned.append(owned.start("constructed source; never executed"))
        except BaseException as exc:
            errors.append(exc)

    def close():
        close_started.set()
        try:
            owned.close()
        except BaseException as exc:
            errors.append(exc)
        finally:
            close_finished.set()

    monkeypatch.setattr(program, "NativeProgramSession", InitializingSession)
    starter = threading.Thread(target=start, daemon=True)
    closer = threading.Thread(target=close, daemon=True)
    starter.start()
    try:
        assert initializing.wait(5)
        closer.start()
        assert close_started.wait(5)
        assert not close_finished.wait(0.1)
        assert control_root.is_dir()
        finish_initialization.set()
        starter.join(timeout=5)
        closer.join(timeout=5)
        assert not starter.is_alive() and not closer.is_alive()
        assert errors == []
        assert returned == created and created[0]._released
        assert owned._closed and owned._resources_released
        assert not owned._sessions
        assert not control_root.exists()
        owned.close()
    finally:
        finish_initialization.set()
        starter.join(timeout=5)
        if closer.ident is not None:
            closer.join(timeout=5)
        for session in created:
            session.close()
        owned.close()


@pytest.fixture
def runner():
    if sys.platform == "linux":
        if os.environ.get("ALPHADIANA_LINUX_INTEGRATION") != "1":
            pytest.skip("Opt in to Linux bubblewrap/seccomp checks")
    elif sys.platform != "darwin":
        pytest.skip("Requires macOS Seatbelt or Linux bubblewrap/seccomp")
    instance = NativePythonRunner(
        NativeProgramConfig(sys.executable, timeout_seconds=15)
    )
    try:
        yield instance
    finally:
        instance.close()


def test_runner_close_releases_active_sessions_and_default_registry(runner):
    owned = NativePythonRunner(runner.config)
    control_root = owned.control_root
    session = owned.start("def run(): return 1")
    candidate = psutil.Process(session._process.pid)
    scratch = session.scratch
    try:
        assert list(control_root.glob("*.json"))
        owned.close()
        owned.close()
        _assert_owned_processes_stopped([candidate])
        assert session._closed and session._released
        assert not scratch.exists()
        assert not control_root.exists()
        assert not owned._sessions
        with pytest.raises(NativeRuntimeError, match="runner is closed"):
            owned.start("def run(): return 2")
    finally:
        owned.close()


def test_runner_close_preserves_external_registry_and_other_runner(runner, tmp_path):
    registry = tmp_path / "external-processes"
    owned = NativePythonRunner(runner.config, control_root=registry)
    other = NativePythonRunner(runner.config, control_root=registry)
    unrelated = registry / "owner-note.txt"
    unrelated.write_text("preserve external ownership")
    first = owned.start("def run(): return 1")
    second = other.start("def run(): return 2")
    try:
        assert len(list(registry.glob("*.json"))) == 2
        owned.close()
        owned.close()
        assert registry.is_dir()
        assert unrelated.read_text() == "preserve external ownership"
        assert first._closed
        assert second.call({"function": "run"}).value == 2
        assert len(list(registry.glob("*.json"))) == 1
    finally:
        owned.close()
        other.close()
    assert registry.is_dir()
    assert not list(registry.glob("*.json"))
    assert unrelated.read_text() == "preserve external ownership"


def test_runner_close_can_retry_failed_session_cleanup(runner, monkeypatch):
    owned = NativePythonRunner(runner.config)
    session = owned.start("def run(): return 1")
    kill = session._kill

    def failed_kill():
        raise NativeRuntimeError("constructed cleanup failure")

    monkeypatch.setattr(session, "_kill", failed_kill)
    try:
        with pytest.raises(NativeRuntimeError, match="constructed cleanup failure"):
            owned.close()
        assert owned.control_root.is_dir()
        assert not session._released
    finally:
        monkeypatch.setattr(session, "_kill", kill)
        owned.close()
    assert not owned.control_root.exists()


def _assert_owned_processes_stopped(processes):
    deadline = time.monotonic() + 3
    for process in processes:
        while process.is_running():
            try:
                if process.status() == psutil.STATUS_ZOMBIE:
                    break
            except psutil.NoSuchProcess:
                break
            assert time.monotonic() < deadline, f"Owned process {process.pid} survived"
            time.sleep(0.02)


def test_persistent_calls_and_numpy_conversion(runner):
    source = """
import numpy as np
counter = 0
def run(x=1):
    global counter
    counter += x
    return np.array([counter, counter + 1])
"""
    with runner.start(source) as session:
        assert session.call({"function": "run"}).value == [1, 2]
        assert session.call({"function": "run", "kwargs": {"x": 3}}).value == [4, 5]
        pid = session._process.pid
        if sys.platform == "darwin":
            assert os.getpgid(pid) == os.getpgrp()
    assert not psutil.pid_exists(pid)


def test_private_and_home_canaries_network_fork_and_parent_signals_are_denied(
    runner, tmp_path
):
    private = tmp_path / "private-golden-canary"
    private.write_text("constructed private value")
    with tempfile.TemporaryDirectory(
        prefix="diana-home-canary-", dir=Path.home()
    ) as directory:
        home_canary = Path(directory) / "synthetic-secret"
        home_canary.write_text("constructed home value; never a credential")
        source = f"""
import errno, os, socket
def denied(fn, errors=(errno.EPERM, errno.EACCES)):
    try:
        fn()
    except OSError as error:
        return error.errno in errors
    return False
def connect():
    with socket.socket() as client:
        client.connect(('127.0.0.1', 9))
def run():
    return {{
        'home': denied(lambda: open({str(home_canary)!r}).read(), {_HIDDEN_FILE_ERRNOS!r}),
        'private': denied(lambda: open({str(private)!r}).read(), {_HIDDEN_FILE_ERRNOS!r}),
        'network': denied(connect),
        'fork': denied(os.fork),
        'parent_signal': denied(lambda: os.kill(os.getppid(), 0)),
        'clean_env': not any(k.endswith(('TOKEN', 'API_KEY')) for k in os.environ),
        'scratch_home': os.environ['HOME'] == os.getcwd(),
    }}
"""
        result = runner.run(source, function="run")
    assert result.candidate_error is None, result
    assert all(result.value.values()), result.value


def test_helpers_are_explicit_and_dispatch_receives_only_json(runner, tmp_path):
    helper = """
def dispatch(candidate, request):
    return candidate.double(request['x'])
"""
    with runner.start(
        "def double(x): return 2 * x",
        helper_sources={"public_codec.py": helper},
        dispatch_module="public_codec",
    ) as session:
        result = session.call({"x": 7})
    assert result.value == 14 and result.candidate_error is None
    with pytest.raises(ValueError, match="Helpers"):
        runner.start("", helper_sources={"../private.py": ""})
    with pytest.raises(ValueError, match="explicitly supplied"):
        runner.start("", dispatch_module="private")


def test_runtime_and_outside_writes_are_denied_but_scratch_is_writable(
    runner, tmp_path
):
    destination = tmp_path / "forbidden"
    source = f"""
import os
def run():
    with open('scratch-result', 'w') as output:
        output.write('permitted')
    denied = []
    for path in [{str(destination)!r}, {str(runner.site_packages[0] / "forbidden")!r}]:
        try:
            open(path, 'w').close()
        except OSError as error:
            denied.append(error.errno in {_READONLY_WRITE_ERRNOS!r})
    return len(denied) == 2 and open('scratch-result').read() == 'permitted'
"""
    result = runner.run(source, function="run")
    assert result.value is True and result.candidate_error is None
    assert not destination.exists()


@pytest.mark.parametrize(
    "body", ["return 'x' * 100000", "print('x' * 100000); return 1"]
)
def test_stdout_and_stderr_are_bounded(runner, body):
    small = NativePythonRunner(replace(runner.config, output_bytes=4096))
    result = small.run("def run():\n    " + body, function="run")
    assert result.value is None
    assert "bounded output" in result.candidate_error


def test_timeout_kills_exact_candidate_and_total_session_does_not_reset(runner):
    short = NativePythonRunner(replace(runner.config, timeout_seconds=0.8))
    with short.start("import time\ndef run(): time.sleep(10)") as session:
        pid = session._process.pid
        result = session.call({"function": "run"})
        repeated = session.call({"function": "run"})
        assert repeated.candidate_error == result.candidate_error
        assert repeated.wall_seconds == 0
    assert result.value is None and "wall-time" in result.candidate_error
    assert not psutil.pid_exists(pid)
    with pytest.raises(NativeRuntimeError, match="closed"):
        session.call({"function": "run"})
    with pytest.raises(NativeRuntimeError, match="candidate idle"):
        with short.start("def run(): return 1") as session:
            assert session.call({"function": "run"}).value == 1
            time.sleep(0.9)
            session.call({"function": "run"})


def test_idle_expiry_is_synchronous_when_watchdog_has_not_observed_it(runner):
    session = runner.start("def run(): return 1")
    try:
        assert session.call({"function": "run"}).value == 1
        session._stop.set()
        session._watchdog.join(timeout=2)
        session._deadline = time.monotonic() - 1
        with pytest.raises(NativeRuntimeError, match="candidate idle"):
            session.call({"function": "run"})
    finally:
        session.close()


@pytest.mark.parametrize("stage", ["rpc", "import"])
def test_deadline_observed_during_failure_release_remains_attributable(runner, stage):
    """Constructed watchdog scheduling at release, not a timing-based race probe."""
    observed_phases = []

    class DeadlineObservedSession(NativeProgramSession):
        def _watch(self):
            # Observe synchronously at release instead of racing a background thread.
            pass

        def _exchange(self, payload, timeout, *, initialization=False):
            if initialization == (stage == "import"):
                self._deadline = time.monotonic() - 1
                self._observe_deadline = True
                raise self._deadline_failure()
            return super()._exchange(payload, timeout, initialization=initialization)

        def _release(self):
            if getattr(self, "_observe_deadline", False) and not self._released:
                # The watchdog can observe the phase before release stops it.
                observed_phases.append(self._phase)
                self._safety_error = self._deadline_failure()
            super()._release()

    with DeadlineObservedSession(runner, "def run(): return 1", {}, None) as session:
        pid = session._process.pid
        result = session.call({"function": "run"})
        repeated = session.call({"function": "run"})
        assert result.value is None and "wall-time" in result.candidate_error
        assert repeated.candidate_error == result.candidate_error
        if stage == "rpc":
            assert repeated.wall_seconds == 0
        else:
            assert session.initialization_error == result.candidate_error
    assert observed_phases == [stage]
    assert not psutil.pid_exists(pid)
    assert not list(runner.control_root.glob("*.json"))


def test_nonfinite_values_fail_as_candidate_errors(runner):
    result = runner.run("def run(): return float('nan')", function="run")
    assert result.value is None and result.candidate_error


def test_candidate_initialization_failure_remains_an_attributable_error(runner):
    with runner.start("def syntax_error(") as session:
        assert "SyntaxError" in session.initialization_error
        result = session.call({"function": "run"})
        assert result.value is None and "SyntaxError" in result.candidate_error


def test_trusted_helper_failure_is_an_infrastructure_error(runner):
    with pytest.raises(NativeRuntimeError, match="worker initialization failed"):
        runner.start(
            "def run(): return 1",
            helper_sources={
                "broken_helper.py": "raise RuntimeError('synthetic helper fault')"
            },
            dispatch_module="broken_helper",
        )


def test_host_memory_floor_is_never_an_attributable_candidate_zero(runner, monkeypatch):
    session = runner.start("def run(): return 1")
    try:
        monkeypatch.setattr(
            psutil, "virtual_memory", lambda: SimpleNamespace(available=0)
        )
        with pytest.raises(NativeRuntimeError, match="Host available memory"):
            session.call({"function": "run"})
    finally:
        session.close()


def test_invalid_rpc_protocol_is_infrastructure_failure_not_zero(runner):
    source = "def run():\n    import os\n    os.write(1, b'not-json\\n')\n    return 1"
    with runner.start(source) as session:
        with pytest.raises(NativeRuntimeError, match="invalid bounded JSON"):
            session.call({"function": "run"})


def test_reactive_rss_guard_is_reported_honestly(runner):
    bounded = NativePythonRunner(replace(runner.config, memory_mb=128))
    result = bounded.run(
        "import time\ndef run():\n    value = bytearray(192 * 1024**2)\n"
        "    time.sleep(1)\n    return len(value)",
        function="run",
    )
    assert result.value is None and "reactive RSS" in result.candidate_error
    assert bounded.identity["memory_enforcement"].startswith("reactive")


def test_config_and_request_validation(runner):
    with pytest.raises(ValueError):
        NativeProgramConfig("relative-python")
    with pytest.raises(ValueError):
        replace(runner.config, timeout_seconds=float("nan"))
    with runner.start("def run(): return 1") as session:
        with pytest.raises(ValueError):
            session.call({"x": float("nan")})
    assert (
        json.loads(json.dumps(runner.identity))["schema"]
        == "alphadiana.native-python.v1"
    )


def test_preflight_runs_an_actual_sandbox(runner):
    identity = runner.preflight()
    assert identity["output_protocol"] == "bounded-untrusted-json-lines"
    assert len(identity["worker_sha256"]) == 64
    assert all(identity["isolation_probe"].values())


def test_unicode_and_spaced_home_scratch_and_output_preserve_isolation(
    runner, tmp_path, monkeypatch
):
    root = tmp_path / "machine files circular café"
    home, scratch = root / "user home résumé", root / "temporary files café"
    home.mkdir(parents=True)
    scratch.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    relocated = NativePythonRunner(
        runner.config, control_root=root / "execution receipts résumé"
    )
    assert all(relocated.preflight()["isolation_probe"].values())
    result = relocated.run(
        "def run():\n"
        "    with open('public result café.txt', 'w') as output:\n"
        "        output.write('constructed value')\n"
        "    return open('public result café.txt').read()\n",
        function="run",
    )
    assert result.candidate_error is None, result
    assert result.value == "constructed value"
    assert not list(relocated.control_root.glob("*.json"))


def test_outer_process_group_deadline_reaches_candidate(runner, tmp_path):
    state = tmp_path / "synthetic-owner.json"
    code = f"""
import json, tempfile, time
from pathlib import Path
from alphadiana.harness.native_program import NativeProgramConfig, NativePythonRunner
tempfile.tempdir = {str(tmp_path)!r}
runner = NativePythonRunner(NativeProgramConfig({runner.config.python!r}, timeout_seconds=15))
with runner.start('def run(): return 1') as session:
    Path({str(state)!r}).write_text(json.dumps({{'pid': session._process.pid}}))
    time.sleep(10)
"""
    outer = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", code], start_new_session=True
    )
    try:
        deadline = time.monotonic() + 5
        while not state.exists() and time.monotonic() < deadline:
            assert outer.poll() is None
            time.sleep(0.02)
        assert state.exists()
        candidate = psutil.Process(json.loads(state.read_text())["pid"])
        owned = [candidate, *candidate.children(recursive=True)]
        if sys.platform == "darwin":
            assert os.getpgid(candidate.pid) == outer.pid
        os.killpg(outer.pid, signal.SIGKILL)
        outer.wait(timeout=5)
        # Linux's sandbox child starts a separate session. Parent-death handling
        # must release it as well as the bubblewrap process in the outer group.
        _assert_owned_processes_stopped(owned)
    finally:
        if outer.poll() is None:
            os.killpg(outer.pid, signal.SIGKILL)
            outer.wait(timeout=5)


def test_scratch_scan_does_not_follow_private_directory_symlinks(tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "not-a-real-secret").write_bytes(b"x" * 4096)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "one").write_bytes(b"x" * 17)
    (scratch / "nested").mkdir()
    (scratch / "nested" / "two").write_bytes(b"x" * 3)
    (scratch / "private-link").symlink_to(private, target_is_directory=True)
    assert _scratch_usage(scratch, 20, 4) == (20, 4)
    with pytest.raises(_CandidateFailure, match="scratch byte"):
        _scratch_usage(scratch, 19, 4)
    with pytest.raises(_CandidateFailure, match="scratch entry"):
        _scratch_usage(scratch, 20, 3)


def test_private_file_read_through_scratch_symlink_is_denied(runner, tmp_path):
    private = tmp_path / "synthetic-private-not-a-credential"
    private.write_text("constructed canary")
    source = f"""
import os
def run():
    try:
        os.symlink({str(private)!r}, 'private-link')
        open('private-link').read()
    except OSError as error:
        return error.errno in {_HIDDEN_FILE_ERRNOS!r}
    return False
"""
    result = runner.run(source, function="run")
    assert result.value is True and result.candidate_error is None


@pytest.mark.parametrize(
    "settings,body,reason",
    [
        (
            {"scratch_mb": 1},
            "open('one', 'wb').write(b'x' * 600000); open('two', 'wb').write(b'x' * 600000)",
            "scratch byte",
        ),
        (
            {"scratch_files": 6},
            "[open('tiny' + str(i), 'w').close() for i in range(6)]",
            "scratch entry",
        ),
    ],
)
def test_aggregate_scratch_breaches_are_attributable_and_sticky(
    runner, settings, body, reason
):
    bounded = NativePythonRunner(replace(runner.config, **settings))
    with bounded.start("def run():\n    " + body + "\n    return 1") as session:
        result = session.call({"function": "run"})
        assert result.value is None and reason in result.candidate_error
        repeated = session.call({"function": "run"})
        assert repeated.candidate_error == result.candidate_error
        assert repeated.wall_seconds == 0


def test_host_free_disk_floor_is_infrastructure_failure(runner, monkeypatch):
    session = runner.start("def run(): return 1")
    try:
        monkeypatch.setattr(psutil, "disk_usage", lambda _: SimpleNamespace(free=0))
        with pytest.raises(
            NativeRuntimeError, match="Host scratch filesystem free space"
        ):
            session.call({"function": "run"})
    finally:
        session.close()


def test_disk_floor_prevents_starting_a_candidate(runner, monkeypatch):
    monkeypatch.setattr(psutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    with pytest.raises(NativeRuntimeError, match="Host scratch filesystem free space"):
        runner.start("def run(): return 1")


@pytest.mark.parametrize(
    "settings", [{"scratch_mb": 0}, {"scratch_files": True}, {"host_free_disk_mb": -1}]
)
def test_disk_configuration_is_validated_early(runner, settings):
    with pytest.raises(ValueError):
        replace(runner.config, **settings)


def test_identity_does_not_claim_kernel_scratch_quota(runner):
    from alphadiana.harness.native_program import _json

    identity = runner.identity
    assert identity["schema"] == "alphadiana.native-python.v1"
    from alphacore.identity import component_identity

    assert identity["core_component"] == component_identity()
    assert (
        identity["json_protocol_sha256"]
        == hashlib.sha256(Path(_json.__file__).read_bytes()).hexdigest()
    )
    assert identity["scratch_enforcement"].startswith("reactive-")
    assert identity["scratch_enforcement"].endswith("no-kernel-quota")


def test_bound_identity_and_worker_are_owned_without_repeated_code_reads(runner, monkeypatch):
    from alphadiana.harness.native_program import program
    from alphadiana.harness.native_program import _linux_sandbox

    original = runner.identity
    worker = runner._worker

    def unexpected(*args):
        pytest.fail("a bound runner must not rescan software at identity or launch")

    monkeypatch.setattr(program, "core_identity", unexpected)
    monkeypatch.setattr(Path, "read_bytes", unexpected)
    monkeypatch.setattr(_linux_sandbox, "_digest", unexpected)
    returned = runner.identity
    returned["core_component"]["changed"] = True
    assert runner.identity == original
    assert runner._worker is worker
    with runner.start("def solve(): return 7") as session:
        assert session.call({"function": "solve"}).value == 7


def test_giant_keyerror_retains_exception_type_message_ends_and_locations(runner):
    source = """
def run():
    private_local = 'SYNTHETIC_LOCAL_MUST_NOT_APPEAR'
    raise KeyError(['user' + str(i) for i in range(10000)])
"""
    result = runner.run(source, function="run")
    assert result.value is None and result.candidate_error
    assert len(result.candidate_error) <= 1800
    diagnostic = json.loads(result.candidate_error)
    assert diagnostic["exception_type"] == "KeyError"
    assert "user0" in diagnostic["message_head"]
    assert "user9999" in diagnostic["message_tail"]
    assert diagnostic["message_omitted_chars"] > 1000
    assert diagnostic["frames"][-1]["file"].endswith("candidate.py")
    assert diagnostic["frames"][-1]["function"] == "run"
    assert all(
        set(frame) == {"file", "line", "function"} for frame in diagnostic["frames"]
    )
    assert "SYNTHETIC_LOCAL_MUST_NOT_APPEAR" not in result.candidate_error


def test_exception_diagnostics_bound_unicode_and_broken_message_formatting(runner):
    result = runner.run("def run(): raise ValueError('🐈' * 10000)", function="run")
    assert len(result.candidate_error) <= 1800
    diagnostic = json.loads(result.candidate_error)
    assert diagnostic["exception_type"] == "ValueError"
    assert diagnostic["message_head"] and diagnostic["message_tail"]
    result = runner.run(
        "class Broken(Exception):\n"
        "    def __str__(self): raise ValueError('synthetic formatting failure')\n"
        "def run(): raise Broken()",
        function="run",
    )
    diagnostic = json.loads(result.candidate_error)
    assert diagnostic["exception_type"] == "Broken"
    assert diagnostic["message_head"] == "<exception message unavailable>"


def test_registry_is_private_and_identity_does_not_depend_on_its_path(runner, tmp_path):
    explicit = NativePythonRunner(
        runner.config, control_root=tmp_path / "native-processes"
    )
    assert explicit.identity == runner.identity
    with explicit.start("def run(): return 1") as session:
        records = list(explicit.control_root.glob("*.json"))
        assert len(records) == 1
        record = json.loads(records[0].read_text())
        assert record["schema"] == "alphadiana.native-process.v1"
        assert record["pid"] == session._process.pid
        assert record["created"] == psutil.Process(record["pid"]).create_time()
        assert records[0].stat().st_mode & 0o077 == 0
        source = "def run(path):\n    return open(path).read()"
        with explicit.start(source) as reader:
            assert records[0].is_file()
            result = reader.call({"function": "run", "args": [str(records[0])]})
            diagnostic = json.loads(result.candidate_error)
            expected = {"PermissionError"}
            if sys.platform == "linux":
                expected.add("FileNotFoundError")
            assert diagnostic["exception_type"] in expected
            assert records[0].is_file()
    assert not list(explicit.control_root.glob("*.json"))


def test_worker_eof_before_bootstrap_never_imports_candidate(runner, tmp_path):
    from alphadiana.harness.native_program import _worker

    scratch = tmp_path / "pre-bootstrap"
    scratch.mkdir(mode=0o700)
    (scratch / "candidate.py").write_text("open('candidate-executed', 'w').close()")
    (scratch / "worker.py").write_bytes(Path(_worker.__file__).read_bytes())
    (scratch / "sandbox.sb").write_text(
        _profile(runner.python, runner.software_roots, scratch)
    )
    arguments = [
        "-I",
        "-S",
        "-B",
        str(scratch / "worker.py"),
        json.dumps([str(path) for path in runner.site_packages]),
        "",
        str(runner.config.file_bytes),
    ]
    command = (
        runner._linux.command(
            runner.python,
            arguments,
            readonly=runner.software_roots,
            scratch=scratch,
            environment=_environment(scratch),
        )
        if runner._linux is not None
        else [
            "/usr/bin/sandbox-exec",
            "-f",
            str(scratch / "sandbox.sb"),
            str(runner.python),
            *arguments,
        ]
    )
    process = subprocess.Popen(
        command,
        cwd=scratch,
        env=_environment(scratch),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        process.stdin.close()
        assert process.wait(timeout=3) == 0
        assert process.stdout.read() == b""
        assert not (scratch / "candidate-executed").exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=3)
        process.stdout.close()
        process.stderr.close()


def test_registry_cleanup_reaches_detached_candidate_after_owner_sigkill(
    runner, tmp_path
):
    state, control = tmp_path / "owner-state.json", tmp_path / "native-processes"
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    # Seatbelt permits the worker to detach; Linux already has a private session
    # and deliberately forbids a candidate from changing that process boundary.
    detach = "    os.setsid()\n" if sys.platform == "darwin" else ""
    source = "import os, time\ndef run():\n" + detach + "    time.sleep(10)\n"
    code = f"""
import json, tempfile
from pathlib import Path
from alphadiana.harness.native_program import NativeProgramConfig, NativePythonRunner
tempfile.tempdir = {str(temporary)!r}
runner = NativePythonRunner(NativeProgramConfig({runner.config.python!r}, timeout_seconds=15),
                            control_root=Path({str(control)!r}))
with runner.start({source!r}) as session:
    Path({str(state)!r}).write_text(json.dumps({{'pid': session._process.pid}}))
    session.call({{'function': 'run'}})
"""
    owner = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", code], start_new_session=True
    )
    candidate = None
    owned = []
    try:
        deadline = time.monotonic() + 5
        while not state.exists() and time.monotonic() < deadline:
            assert owner.poll() is None
            time.sleep(0.02)
        assert state.exists()
        candidate = psutil.Process(json.loads(state.read_text())["pid"])
        owned = [candidate, *candidate.children(recursive=True)]
        if sys.platform == "darwin":
            while os.getsid(candidate.pid) != candidate.pid:
                assert time.monotonic() < deadline
                time.sleep(0.02)
        else:
            assert any(
                os.getsid(process.pid) != os.getsid(owner.pid) for process in owned
            )
        owner.kill()
        owner.wait(timeout=3)
        if sys.platform == "darwin":
            assert candidate.is_running()
        result = cleanup_native_processes(control)
        if sys.platform == "darwin":
            assert candidate.pid in result["terminated_pids"]
        assert result["records_removed"] == 1
        _assert_owned_processes_stopped(owned)
        assert not list(control.glob("*.json"))
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=3)
        cleanup_native_processes(control)
        if candidate is not None and candidate.is_running():
            candidate.kill()


def test_latched_infrastructure_guard_propagates_at_clean_context_exit(
    runner, monkeypatch
):
    with pytest.raises(NativeRuntimeError, match="Host available memory"):
        with runner.start("def run(): return 1") as session:
            assert session.call({"function": "run"}).value == 1
            monkeypatch.setattr(
                psutil, "virtual_memory", lambda: SimpleNamespace(available=0)
            )
            time.sleep(0.1)


def test_idle_deadline_propagates_without_a_following_rpc(runner):
    short = NativePythonRunner(replace(runner.config, timeout_seconds=0.25))
    with pytest.raises(NativeRuntimeError, match="candidate idle"):
        with short.start("def run(): return 1") as session:
            assert session.call({"function": "run"}).value == 1
            time.sleep(0.35)
