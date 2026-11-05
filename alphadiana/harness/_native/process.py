"""Owned subprocess execution for native CLI and JSON bridge harnesses."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import json
import math
import os
import re
import signal
import subprocess
import sys
import uuid
from pathlib import Path


LEASE_SCHEMA = "alphadiana.native-process-lease.v1"


def _process_api():
    try:
        import psutil
    except ImportError as exc:
        raise RuntimeError(
            "Host process execution requires alphadiana[native-process]"
        ) from exc
    return psutil


def _process_lease(pid):
    process = _process_api().Process(pid)
    return {
        "schema": LEASE_SCHEMA,
        "pid": pid,
        "create_time": process.create_time(),
    }


def run_native(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    log: Path,
    timeout: float | None,
    input_text: str | None = None,
    lease_dir: Path | None = None,
) -> subprocess.CompletedProcess[str] | None:
    """Execute a native command; optionally exchange a JSON request/response."""
    capture = input_text is not None
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE if capture else None,
            stdout=subprocess.PIPE if capture else stream,
            stderr=subprocess.PIPE if capture else subprocess.STDOUT,
            text=capture,
            start_new_session=True,
        )
        lease = None
        result = None
        try:
            if lease_dir is not None:
                lease = lease_dir / f"{process.pid}.json"
                try:
                    lease.write_text(json.dumps(_process_lease(process.pid)))
                except _process_api().NoSuchProcess:
                    if process.poll() is None:
                        raise
            if capture:
                stdout, stderr = process.communicate(input_text, timeout=timeout)
                result = subprocess.CompletedProcess(
                    process.args, process.returncode, stdout, stderr
                )
                stream.write(stdout + stderr)
                result.check_returncode()
                return result
            code = process.wait(timeout=timeout)
            if code:
                raise RuntimeError(f"Native harness exited {code}; diagnostics: {log}")
        finally:
            # Preserve the existing command lifecycle, including descendants
            # that outlive their leader or ignore SIGTERM.
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                invocation = env.get("ALPHADIANA_PROCESS_INVOCATION")
                if invocation is not None:
                    _cleanup_marked_processes("ALPHADIANA_PROCESS_INVOCATION", invocation)
                if capture and result is None:
                    stdout, stderr = process.communicate(timeout=10)
                    stream.write(stdout + stderr)
                if lease is not None:
                    lease.unlink(missing_ok=True)


def validate_process_settings(config, executable_key):
    _process_api()
    if {"pi_bin", "dsh_python"}.intersection(config) != {executable_key}:
        raise ValueError(f"process runtime requires exactly one native executable: {executable_key}")
    for key in (executable_key, "process_root"):
        path = Path(config.get(key, ""))
        if not path.is_absolute():
            raise ValueError(f"{key} must be an absolute local path")
    executable = Path(config[executable_key])
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError(f"{executable_key} must be an installed executable")
    root = Path(config["process_root"])
    if not root.is_dir() or root.is_symlink() or root.stat().st_uid != os.getuid():
        raise ValueError("process_root must be an owned local directory")
    if root.stat().st_mode & 0o077:
        raise ValueError("process_root must have private directory permissions")
    if sys.platform != "linux":
        raise ValueError(
            "runtime=process requires Linux for reliable detached-process cleanup; "
            "macOS protected system executables do not expose ownership markers. "
            "Use an independently validated Linux container runtime."
        )


def _start_ticks(pid):
    """Read the identity recorded by older Linux-only leases."""
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def _validate_lease(lease):
    if (
        not isinstance(lease, dict)
        or type(lease.get("pid")) is not int
        or lease["pid"] <= 1
    ):
        raise ValueError("invalid process cleanup lease")
    if set(lease) == {"pid", "start_ticks"}:
        if (
            sys.platform != "linux"
            or not isinstance(lease["start_ticks"], str)
            or not lease["start_ticks"].isdigit()
        ):
            raise ValueError("invalid legacy Linux process cleanup lease")
        return
    created = lease.get("create_time")
    if (
        set(lease) != {"schema", "pid", "create_time"}
        or lease["schema"] != LEASE_SCHEMA
        or type(created) not in {int, float}
        or not math.isfinite(created)
        or created <= 0
    ):
        raise ValueError("invalid process cleanup lease")


def _cleanup_marked_processes(key, execution_id):
    """Kill only individually identified same-user descendants, never their peers.

    A marker is a lifecycle aid for trusted host processes, not a security
    boundary: code with the user's privileges can remove its own marker.
    """
    api = _process_api()
    for process in api.process_iter():
        if process.pid == os.getpid():
            continue
        try:
            if process.uids().real != os.getuid():
                continue
            created = process.create_time()
            if process.environ().get(key) != execution_id:
                continue
            # A fresh Process avoids psutil's identity cache when checking reuse.
            current = api.Process(process.pid)
            if (
                current.create_time() == created
                and current.environ().get(key) == execution_id
            ):
                current.kill()
        except (api.NoSuchProcess, api.ZombieProcess, api.AccessDenied):
            continue


def cleanup_execution(execution_id, process_root):
    """Reclaim recorded leaders and detached groups belonging to this execution."""
    if not re.fullmatch(r"[0-9a-f]{32}", execution_id):
        raise ValueError("invalid process execution identifier")
    directory = Path(process_root) / "leases" / execution_id
    if not directory.exists():
        return
    for ancestor in (Path(process_root), directory.parent, directory):
        if ancestor.is_symlink() or not ancestor.is_dir() or ancestor.stat().st_uid != os.getuid():
            raise ValueError("process leases must be an owned local directory")
    leases = list(directory.glob("*.json"))
    records = []
    for path in leases:
        if path.is_symlink() or path.stat().st_uid != os.getuid():
            raise ValueError("process cleanup lease must be an owned local file")
        lease = json.loads(path.read_text())
        _validate_lease(lease)
        records.append(lease)
    api = _process_api()
    for lease in records:
        pid = lease["pid"]
        try:
            process = api.Process(pid)
            if process.uids().real != os.getuid():
                continue
            matches = (
                _start_ticks(pid) == lease["start_ticks"]
                if "start_ticks" in lease
                else process.create_time() == lease["create_time"]
            )
            if matches and process.is_running() and os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
        except (FileNotFoundError, ProcessLookupError, api.NoSuchProcess):
            pass
    # Pi starts shells in separate process groups. Reclaim them by the inherited
    # execution marker after stopping the bridges, even when a leader still existed.
    _cleanup_marked_processes("ALPHADIANA_PROCESS_EXECUTION", execution_id)
    for path in leases:
        path.unlink(missing_ok=True)
    directory.rmdir()


def run_bridge(request, public, root, config, timeout, execution_id):
    """Run the same JSON bridge with an owned work/home and bounded process group."""
    work, home = root / "work", root / "home"
    work.mkdir(mode=0o700)
    home.mkdir(mode=0o700)
    request = {**request, "input_dir": str(public), "work_dir": str(work)}
    request["config"] = dict(request["config"])
    if "candidate_entry" in config:
        request["config"]["candidate_path"] = str(
            Path(config["candidate_root"]).resolve() / config["candidate_entry"]
        )
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "LANG", "LC_ALL", "TMPDIR"}
    }
    environment.update(
        HOME=str(home),
        PYTHONDONTWRITEBYTECODE="1",
        ALPHADIANA_PROCESS_EXECUTION=execution_id,
        ALPHADIANA_PROCESS_INVOCATION=uuid.uuid4().hex,
    )
    bridge = Path(__file__).with_name("deploy") / "bridge.py"
    leases = Path(config["process_root"]) / "leases" / execution_id
    leases.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return run_native(
            [config.get("dsh_python", sys.executable), str(bridge)],
            cwd=work,
            env=environment,
            log=root / "bridge.log",
            timeout=timeout,
            input_text=json.dumps(request),
            lease_dir=leases,
        )
    finally:
        try:
            leases.rmdir()
        except OSError:
            pass

# Retain historical trusted pickle and reflection paths through the compatibility alias.
_process_api.__module__ = 'alphadiana.harness._internal.native_process'
_process_lease.__module__ = 'alphadiana.harness._internal.native_process'
run_native.__module__ = 'alphadiana.harness._internal.native_process'
validate_process_settings.__module__ = 'alphadiana.harness._internal.native_process'
_start_ticks.__module__ = 'alphadiana.harness._internal.native_process'
_validate_lease.__module__ = 'alphadiana.harness._internal.native_process'
_cleanup_marked_processes.__module__ = 'alphadiana.harness._internal.native_process'
cleanup_execution.__module__ = 'alphadiana.harness._internal.native_process'
run_bridge.__module__ = 'alphadiana.harness._internal.native_process'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.native_process'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'native_process', _sys.modules[__name__])
