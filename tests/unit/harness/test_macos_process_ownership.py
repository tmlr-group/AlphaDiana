"""Actual Darwin ownership, detached SIP tools and abrupt-controller recovery."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from alphadiana.harness._native import macos_process
from alphadiana.harness._native.process import cleanup_execution, run_native

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="native macOS ownership"
)


def running(pid):
    try:
        return psutil.Process(pid).status() not in {
            psutil.STATUS_ZOMBIE,
            psutil.STATUS_DEAD,
        }
    except psutil.NoSuchProcess:
        return False


def wait_for(path):
    deadline = time.monotonic() + 10
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert path.exists(), "owned child did not start"


def record(path):
    value = {
        "schema": macos_process.SCHEMA,
        "invocation": path.stem.removeprefix("macos-"),
        "uninspectable": macos_process._uninspectable_before_launch(),
    }
    path.write_text(json.dumps(value))
    path.chmod(0o600)
    return value


@pytest.mark.parametrize("exit_mode", ["success", "error", "timeout"])
def test_detached_protected_double_fork_is_reclaimed(tmp_path, exit_mode):
    pid_file = tmp_path / "pid"
    # Two parents exit before the protected /bin/sleep descendant is inspected.
    child = (
        "import os; from pathlib import Path; os.setsid(); "
        f"Path({str(pid_file)!r}).write_text(str(os.getpid())); "
        "os.execl('/bin/sleep','sleep','30')"
    )
    intermediate = (
        "import subprocess,sys; "
        f"subprocess.Popen([sys.executable,'-c',{child!r}], "
        "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
    )
    parent = (
        "import subprocess,sys,time; from pathlib import Path; "
        f"subprocess.run([sys.executable,'-c',{intermediate!r}],check=True); "
        "time.sleep(0.2); "
        + (
            "time.sleep(30)"
            if exit_mode == "timeout"
            else f"sys.exit({exit_mode == 'error'})"
        )
    )
    try:
        kwargs = dict(
            cwd=tmp_path, env=dict(os.environ), log=tmp_path / "native.log", timeout=1
        )
        if exit_mode == "success":
            run_native([sys.executable, "-c", parent], **kwargs)
        else:
            with pytest.raises(
                subprocess.TimeoutExpired if exit_mode == "timeout" else RuntimeError
            ):
                run_native([sys.executable, "-c", parent], **kwargs)
        pid = int(pid_file.read_text())
        assert not running(pid)
    finally:
        if pid_file.exists() and running(int(pid_file.read_text())):
            os.kill(int(pid_file.read_text()), signal.SIGKILL)


@pytest.mark.parametrize("leader_exited", [False, True])
def test_recovery_after_controller_death_preserves_sibling(tmp_path, leader_exited):
    root = tmp_path / "processes"
    root.mkdir(mode=0o700)
    ident = os.urandom(16).hex()
    leases = root / "leases" / ident
    leases.mkdir(parents=True, mode=0o700)
    marker = tmp_path / "owned.pid"
    parent_marker = tmp_path / "parent.pid"
    target = (
        "import subprocess,time,os; from pathlib import Path; "
        "child=subprocess.Popen(['/bin/sleep','30'],start_new_session=True); "
        f"Path({str(marker)!r}).write_text(str(child.pid)); "
        f"Path({str(parent_marker)!r}).write_text(str(os.getpid())); "
        "time.sleep(30)"
    )
    controller_code = (
        "import os,sys;from pathlib import Path;"
        "from alphadiana.harness._native.process import run_native;"
        f"run_native([sys.executable,'-c',{target!r}],cwd=Path({str(tmp_path)!r}),"
        f"env=dict(os.environ),log=Path({str(tmp_path / 'log')!r}),timeout=30,"
        f"lease_dir=Path({str(leases)!r}))"
    )
    sibling = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
    controller = subprocess.Popen([sys.executable, "-c", controller_code])
    owned = parent = None
    try:
        wait_for(marker)
        wait_for(parent_marker)
        owned, parent = int(marker.read_text()), int(parent_marker.read_text())
        assert not psutil.Process(owned).environ(), (
            "witness must exercise hidden SIP environment"
        )
        controller.kill()
        controller.wait()
        if leader_exited:
            os.kill(parent, signal.SIGKILL)
            deadline = time.monotonic() + 3
            while running(parent) and time.monotonic() < deadline:
                time.sleep(0.01)
        cleanup_execution(ident, root)
        assert not running(owned)
        assert not running(parent)
        assert sibling.poll() is None
        assert not leases.exists()
        cleanup_execution(ident, root)
    finally:
        controller.kill()
        controller.wait()
        for pid in (owned, parent, sibling.pid):
            if pid is not None and running(pid):
                os.kill(pid, signal.SIGKILL)
        sibling.wait()


def test_late_wrapper_cannot_launch_after_cleanup(tmp_path):
    path = tmp_path / f"macos-{os.urandom(16).hex()}.json"
    record(path)
    macos_process.cleanup_lease(path)
    marker = tmp_path / "forbidden"
    result = subprocess.run(
        [
            sys.executable,
            str(Path(macos_process.__file__)),
            "--exec",
            str(path),
            sys.executable,
            "-c",
            f"from pathlib import Path;Path({str(marker)!r}).touch()",
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert not marker.exists()


def test_unknown_ownership_failure_retains_lease(tmp_path, monkeypatch):
    path = tmp_path / f"macos-{os.urandom(16).hex()}.json"
    record(path)

    def unknown(*args):
        raise macos_process.MacOSOwnershipError("cannot determine ownership")

    monkeypatch.setattr(macos_process, "_members", unknown)
    with pytest.raises(macos_process.MacOSOwnershipError, match="ownership"):
        macos_process.cleanup_lease(path)
    assert path.exists()


def test_malformed_mac_lease_validated_before_other_cleanup(tmp_path):
    ident = os.urandom(16).hex()
    directory = tmp_path / "leases" / ident
    directory.mkdir(parents=True)
    path = directory / f"macos-{os.urandom(16).hex()}.json"
    value = record(path)
    value["invocation"] = "b" * 32
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="lease"):
        cleanup_execution(ident, tmp_path)
    assert path.exists()


def test_pid_reuse_does_not_inherit_prelaunch_exclusion(tmp_path, monkeypatch):
    import types

    fake = types.SimpleNamespace(
        pid=123,
        uids=lambda: types.SimpleNamespace(real=os.getuid()),
        create_time=lambda: 200,
    )
    monkeypatch.setattr(psutil, "process_iter", lambda: [fake])
    monkeypatch.setattr(
        macos_process,
        "container_label",
        lambda pid: (_ for _ in ()).throw(macos_process.MacOSOwnershipError("unknown")),
    )
    with pytest.raises(macos_process.MacOSOwnershipError):
        list(macos_process._members("owned", {(123, 100)}))


def test_normal_completion_preserves_other_label_in_same_execution(tmp_path):
    lease = tmp_path / f"macos-{os.urandom(16).hex()}.json"
    value = record(lease)
    label = macos_process.validate_lease(lease, value)
    sibling = subprocess.Popen(
        [
            sys.executable,
            str(Path(macos_process.__file__)),
            "--exec",
            str(lease),
            "/bin/sleep",
            "30",
        ]
    )
    try:
        deadline = time.monotonic() + 5
        while (
            macos_process.container_label(sibling.pid) != label
            and time.monotonic() < deadline
        ):
            time.sleep(0.01)
        assert macos_process.container_label(sibling.pid) == label
        run_native(
            ["/usr/bin/true"],
            cwd=tmp_path,
            env=dict(os.environ),
            log=tmp_path / "log",
            timeout=5,
            lease_dir=tmp_path,
        )
        assert sibling.poll() is None
        assert lease.exists()
    finally:
        macos_process.cleanup_lease(lease)
        sibling.wait(timeout=5)


def test_label_cannot_be_replaced_by_nested_profile(tmp_path):
    path = tmp_path / f"macos-{os.urandom(16).hex()}.json"
    record(path)
    code = (
        "import sys;sys.path.insert(0,"
        + repr(str(Path(macos_process.__file__).parent))
        + ");"
        "import macos_process as m;import os;"
        "before=m.container_label(os.getpid());"
        "\ntry:m._apply('/private/tmp/not-the-owner')\n"
        "except m.MacOSOwnershipError:pass\n"
        "else:raise AssertionError('label was mutable')\n"
        "assert m.container_label(os.getpid())==before"
    )
    try:
        completed = subprocess.run(
            [
                sys.executable,
                str(Path(macos_process.__file__)),
                "--exec",
                str(path),
                sys.executable,
                "-c",
                code,
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert completed.returncode == 0, completed.stderr
    finally:
        macos_process.cleanup_lease(path)


def test_exit_during_freeze_is_already_settled(monkeypatch):
    import types

    def gone():
        raise psutil.NoSuchProcess(123)

    values = iter([[types.SimpleNamespace(pid=123, create_time=gone)], [], []])
    monkeypatch.setattr(macos_process, "_members", lambda *args: iter(next(values)))
    macos_process._settle("owned", set())


def test_ownership_preflight_consumes_invocation_deadline(tmp_path, monkeypatch):
    times = iter([0.0, 2.0])
    monkeypatch.setattr(macos_process.time, "monotonic", lambda: next(times))
    monkeypatch.setattr(macos_process, "_uninspectable_before_launch", lambda: [])
    monkeypatch.setattr(macos_process, "cleanup_lease", lambda path: path.unlink())
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("expired target launched")
    )
    with pytest.raises(subprocess.TimeoutExpired):
        run_native(
            ["/usr/bin/true"], cwd=tmp_path, env={}, log=tmp_path / "log", timeout=1
        )
