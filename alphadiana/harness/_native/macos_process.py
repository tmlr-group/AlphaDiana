"""Kernel-labelled ownership for trusted macOS native invocations.

Seatbelt's container label survives fork, exec, setsid and parent exit, including
Apple-protected executables whose environments cannot be inspected. The profile
defaults to ordinary host access. The explicit protected generation profile
adds a deny-default data sandbox to the same inherited ownership identity.
Private SPI availability and label inheritance are checked before target launch.
"""

from __future__ import annotations

import ctypes
import errno
import fcntl
import functools
import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

SCHEMA = "alphadiana.native-macos-lease.v1"
PROTECTED_SCHEMA = "alphadiana.native-macos-lease.v2"
_NAME = re.compile(r"macos-([0-9a-f]{32})\.json\Z")


class MacOSOwnershipError(RuntimeError):
    """Native ownership could not be established or completely settled."""


class _Profile(ctypes.Structure):
    # Apple WebKit SandboxSPI.h / Chromium sandbox/mac/seatbelt.cc.
    _fields_ = [
        ("builtin", ctypes.c_char_p),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_size_t),
    ]


@functools.lru_cache(maxsize=1)
def _library():
    if sys.platform != "darwin":
        raise MacOSOwnershipError("macOS ownership is only available on Darwin")
    try:
        lib = ctypes.CDLL("/usr/lib/libsandbox.dylib", use_errno=True)
        lib.sandbox_compile_string.argtypes = [
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_char_p),
        ]
        lib.sandbox_compile_string.restype = ctypes.POINTER(_Profile)
        lib.sandbox_apply_bytecode.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
        ]
        lib.sandbox_container_path_for_pid.argtypes = [
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        lib.sandbox_free_profile.argtypes = [ctypes.POINTER(_Profile)]
        lib.sandbox_free_error.argtypes = [ctypes.c_char_p]
    except (OSError, AttributeError) as error:
        raise MacOSOwnershipError(
            "Required macOS Seatbelt ownership API is unavailable"
        ) from error
    return lib


def container_label(pid):
    buffer = ctypes.create_string_buffer(4096)
    ctypes.set_errno(0)
    if _library().sandbox_container_path_for_pid(pid, buffer, len(buffer)) != 0:
        code = ctypes.get_errno()
        if code in {errno.ENOENT, errno.ESRCH, errno.ENOTSUP}:
            return None
        raise MacOSOwnershipError(
            f"Cannot inspect macOS process ownership (errno {code})"
        )
    return os.fsdecode(buffer.value)


def _apply(label, sandbox_profile=None):
    lib = _library()
    error = ctypes.c_char_p()
    profile = lib.sandbox_compile_string(
        (sandbox_profile or "(version 1)(allow default)").encode(),
        None,
        ctypes.byref(error),
    )
    if not profile:
        diagnostic = (
            error.value.decode(errors="replace") if error.value else "unknown error"
        )
        if error:
            lib.sandbox_free_error(error)
        raise MacOSOwnershipError(
            "Cannot compile macOS ownership profile: " + diagnostic
        )
    try:
        if (
            lib.sandbox_apply_bytecode(
                profile.contents.data, profile.contents.size, os.fsencode(label)
            )
            != 0
        ):
            raise MacOSOwnershipError(
                "Cannot establish macOS ownership; nested/restricted sandboxes are unsupported "
                f"(errno {ctypes.get_errno()})"
            )
    finally:
        lib.sandbox_free_profile(profile)
    if container_label(os.getpid()) != label:
        raise MacOSOwnershipError("macOS did not retain the invocation ownership label")


def validate_lease(path, record):
    match = _NAME.fullmatch(path.name)
    if (
        not match
        or not isinstance(record, dict)
        or set(record)
        not in (
            {"schema", "invocation", "uninspectable"},
            {"schema", "invocation", "uninspectable", "sandbox_profile"},
        )
        or (
            "sandbox_profile" in record
            and (
                not isinstance(record["sandbox_profile"], str)
                or not record["sandbox_profile"].startswith(
                    "(version 1)\n(deny default)\n"
                )
            )
        )
        or record["schema"]
        != (PROTECTED_SCHEMA if "sandbox_profile" in record else SCHEMA)
        or record["invocation"] != match[1]
        or not isinstance(record["uninspectable"], list)
    ):
        raise ValueError("invalid macOS process cleanup lease")
    for identity in record["uninspectable"]:
        if (
            not isinstance(identity, list)
            or len(identity) != 2
            or type(identity[0]) is not int
            or identity[0] <= 0
            or type(identity[1]) not in {int, float}
            or not math.isfinite(identity[1])
            or identity[1] <= 0
        ):
            raise ValueError("invalid macOS prelaunch process identity")
    return str(path.parent.resolve() / (path.stem + ".label"))


def _locked_record(path):
    # NOFOLLOW also prevents a late symlink replacement from redirecting a lock.
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    stream = os.fdopen(descriptor, "r")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX)
        status = os.fstat(stream.fileno())
        current = path.lstat()
        if (
            not stat.S_ISREG(status.st_mode)
            or status.st_uid != os.getuid()
            or status.st_mode & 0o077
            or (status.st_dev, status.st_ino) != (current.st_dev, current.st_ino)
        ):
            raise ValueError("macOS process lease must be an owned private file")
        record = json.load(stream)
        label = validate_lease(path, record)
        return stream, label, record
    except BaseException:
        stream.close()
        raise


def _launch(path, argv):
    # A cleanup that wins this lock deletes the lease. A late wrapper must fail;
    # a wrapper that wins labels itself before cleanup can inspect descendants.
    stream, label, record = _locked_record(path)
    try:
        _apply(label, record.get("sandbox_profile"))
    finally:
        stream.close()
    os.execvpe(argv[0], argv, os.environ)


def _members(label, excluded):
    import psutil

    for process in psutil.process_iter():
        try:
            if process.uids().real != os.getuid():
                continue
            created = process.create_time()
            if (process.pid, created) in excluded:
                continue
            if container_label(process.pid) != label:
                continue
            current = psutil.Process(process.pid)
            if (
                current.create_time() == created
                and container_label(process.pid) == label
            ):
                if current.pid == os.getpid():
                    raise MacOSOwnershipError(
                        "Cleanup cannot target its own ownership label"
                    )
                if current.status() not in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}:
                    yield current
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except psutil.AccessDenied as error:
            raise MacOSOwnershipError(
                "Cannot inspect same-user process ownership"
            ) from error


def _settle(label, excluded, timeout=10):
    import psutil

    deadline = time.monotonic() + timeout
    while True:
        stopped = {}
        # Stop the full labelled family before killing: a detached child created
        # during enumeration is found by the next scan, without ancestry polling.
        while True:
            found = list(_members(label, excluded))
            added = False
            for process in found:
                try:
                    identity = (process.pid, process.create_time())
                    if identity in stopped:
                        continue
                    process.send_signal(signal.SIGSTOP)
                    stopped[identity] = process
                    added = True
                except psutil.NoSuchProcess:
                    pass
            if not added:
                break
            if time.monotonic() >= deadline:
                raise MacOSOwnershipError("macOS ownership cleanup did not settle")
        for process in stopped.values():
            try:
                if container_label(process.pid) == label:
                    process.kill()  # psutil additionally checks process creation identity.
            except psutil.NoSuchProcess:
                pass
        if not list(_members(label, excluded)):
            return
        if time.monotonic() >= deadline:
            raise MacOSOwnershipError("macOS owned processes remain after cleanup")
        time.sleep(0.01)


def cleanup_lease(path):
    try:
        stream, label, record = _locked_record(path)
    except FileNotFoundError:
        return
    try:
        _settle(label, {tuple(identity) for identity in record["uninspectable"]})
        path.unlink()
    finally:
        stream.close()


def _uninspectable_before_launch():
    """Exclude only exact pre-existing identities, never an unknown new child.

    Some unrelated application sandboxes refuse label queries even for their own
    user. Snapshot these before dispatch; PID reuse does not inherit exclusion.
    """
    import psutil

    excluded = []
    for process in psutil.process_iter():
        try:
            if process.uids().real != os.getuid():
                continue
            created = process.create_time()
            try:
                container_label(process.pid)
            except MacOSOwnershipError:
                excluded.append([process.pid, created])
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            pass
    return excluded


def run_native(
    argv,
    *,
    cwd,
    env,
    log,
    timeout,
    input_text=None,
    lease_dir=None,
    sandbox_profile=None,
    terminate_grace_s=None,
    on_start=None,
    on_terminate=None,
):
    started = time.monotonic()
    temporary = (
        Path(tempfile.mkdtemp(prefix="diana-macos-")) if lease_dir is None else None
    )
    directory = Path(lease_dir) if lease_dir is not None else temporary
    token = uuid.uuid4().hex
    lease = directory / f"macos-{token}.json"
    try:
        # Capture unrelated unreadable identities before any target can exist.
        excluded = _uninspectable_before_launch()
        descriptor = os.open(lease, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(
                {
                    "schema": PROTECTED_SCHEMA
                    if sandbox_profile is not None
                    else SCHEMA,
                    "invocation": token,
                    "uninspectable": excluded,
                    **(
                        {"sandbox_profile": sandbox_profile}
                        if sandbox_profile is not None
                        else {}
                    ),
                },
                stream,
            )
            stream.flush()
            os.fsync(stream.fileno())
        process = None
        result = None
        capture = input_text is not None
        with log.open("w", encoding="utf-8") as stream:
            try:
                remaining = (
                    None if timeout is None else timeout - (time.monotonic() - started)
                )
                if remaining is not None and remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                process = subprocess.Popen(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--exec",
                        str(lease),
                        *argv,
                    ],
                    cwd=cwd,
                    env=env,
                    stdin=subprocess.PIPE if capture else None,
                    stdout=subprocess.PIPE if capture else stream,
                    stderr=subprocess.PIPE if capture else subprocess.STDOUT,
                    text=capture,
                    start_new_session=True,
                )
                if on_start is not None:
                    on_start(process)
                if capture:
                    stdout, stderr = process.communicate(input_text, timeout=remaining)
                    result = subprocess.CompletedProcess(
                        argv, process.returncode, stdout, stderr
                    )
                    stream.write(stdout + stderr)
                    result.check_returncode()
                    return result
                code = process.wait(timeout=remaining)
                if code:
                    raise RuntimeError(
                        f"Native harness exited {code}; diagnostics: {log}"
                    )
            finally:
                settled = False
                try:
                    try:
                        if process is not None:
                            if on_terminate is not None:
                                on_terminate(process)
                            elif (
                                terminate_grace_s is not None and process.poll() is None
                            ):
                                process.terminate()
                                process.wait(timeout=terminate_grace_s)
                    except (ProcessLookupError, subprocess.TimeoutExpired):
                        pass
                    finally:
                        cleanup_lease(lease)
                        settled = True
                finally:
                    if process is not None:
                        # A pre-label wrapper can remain; the removed lease prevents
                        # late dispatch. On cleanup error kill the known leader too,
                        # but retain its lease for external descendant reconciliation.
                        if not settled:
                            process.kill()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=10)
                        if capture and result is None and settled:
                            stdout, stderr = process.communicate(timeout=10)
                            stream.write(stdout + stderr)
    finally:
        if temporary is not None:
            try:
                temporary.rmdir()
            except OSError:
                pass  # An unsettled lease must survive, even without an outer owner.


@functools.lru_cache(maxsize=1)
def validate_capability():
    _library()
    try:
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--probe"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise MacOSOwnershipError(
            "macOS native ownership capability probe failed"
        ) from error
    if completed.returncode or completed.stdout.strip() != "owned":
        raise MacOSOwnershipError(
            "macOS native ownership capability probe failed; nested/restricted sandboxes "
            "or unsupported Seatbelt APIs cannot run native targets"
        )


def _probe():
    # No target/model code: confirm a protected executable inherits the kernel
    # label across a new session. Parent-death coverage lives in the real tests.
    label = f"/private/tmp/alphadiana-probe-{uuid.uuid4().hex}"
    _apply(label)
    process = subprocess.Popen(["/bin/sleep", "5"], start_new_session=True)
    try:
        if container_label(process.pid) != label:
            raise MacOSOwnershipError("Protected executable did not inherit ownership")
        print("owned")
    finally:
        process.kill()
        process.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["--probe"]:
        _probe()
    elif len(sys.argv) >= 4 and sys.argv[1] == "--exec":
        _launch(Path(sys.argv[2]), sys.argv[3:])
    else:
        raise SystemExit("Expected --probe or --exec LEASE COMMAND [ARG ...]")
