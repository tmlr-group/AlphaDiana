"""Candidate-only isolated Python execution with bounded, untrusted JSON RPC.

The original verifier must run outside this process. Seatbelt denies host reads,
network, fork, and cross-process authority. Linux uses bubblewrap plus a trusted
post-exec seccomp boundary with the same authority restrictions. Memory
and host-free-memory checks are reactive, not cgroup hard limits. Scratch byte,
entry-count, and free-disk checks are reactive, not a kernel filesystem quota.
Numeric thread environment settings are requests to libraries, not a CPU-core allocation.
"""

from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import re
import selectors
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil

from . import _json
from ._json import _json_value


class NativeRuntimeError(RuntimeError):
    """Native isolation or RPC failed; no trusted candidate result exists."""


class _CandidateFailure(Exception):
    """An established candidate process exceeded its declared execution limits."""


_PROCESS_RECORD = re.compile(r"^[0-9a-f]{32}\.json$")
_PROCESS_SCHEMA = "alphadiana.native-process.v1"


def _control_directory(path, *, create):
    path = Path(path)
    if not path.is_absolute():
        raise NativeRuntimeError(
            "Native process registry must have an absolute private path"
        )
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    try:
        status = path.lstat()
    except FileNotFoundError:
        if not create:
            return None
        raise
    if (
        not stat.S_ISDIR(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o077
    ):
        raise NativeRuntimeError(
            "Native process registry must be an owned private directory"
        )
    return path.resolve(strict=True)


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _register_process(control_root, process):
    record = {
        "schema": _PROCESS_SCHEMA,
        "pid": process.pid,
        "created": process.create_time(),
    }
    token = uuid.uuid4().hex
    pending, destination = (
        control_root / ("." + token + ".pending"),
        control_root / (token + ".json"),
    )
    descriptor = os.open(
        pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600
    )
    with os.fdopen(descriptor, "w") as stream:
        json.dump(record, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending, destination)
    _sync_directory(control_root)
    return destination


def _read_process_record(path):
    try:
        descriptor = os.open(
            path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
        )
        with os.fdopen(descriptor, "r") as stream:
            status = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(status.st_mode)
                or status.st_uid != os.getuid()
                or stat.S_IMODE(status.st_mode) & 0o077
                or status.st_nlink != 1
                or status.st_size > 4096
            ):
                raise NativeRuntimeError("Unsafe native process registry record")
            record = json.load(stream)
    except (OSError, ValueError) as exc:
        raise NativeRuntimeError("Cannot read native process registry record") from exc
    if (
        not isinstance(record, dict)
        or set(record) != {"schema", "pid", "created"}
        or record["schema"] != _PROCESS_SCHEMA
        or type(record["pid"]) is not int
        or record["pid"] <= 1
        or type(record["created"]) not in (int, float)
        or not math.isfinite(record["created"])
        or record["created"] <= 0
    ):
        raise NativeRuntimeError("Invalid native process registry identity")
    return record


def _stop_process(process):
    """psutil checks PID reuse before signaling these exact process instances."""
    try:
        processes = [*reversed(process.children(recursive=True)), process]
    except psutil.NoSuchProcess:
        return
    for owned in processes:
        try:
            owned.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(processes, timeout=5)
    if any(p.is_running() and p.status() != psutil.STATUS_ZOMBIE for p in alive):
        raise NativeRuntimeError("An owned native candidate process did not stop")


def cleanup_native_processes(control_root):
    """Release registered exact PID/creation identities, even after setsid()."""
    root = _control_directory(control_root, create=False)
    if root is None:
        return {"records_removed": 0, "terminated_pids": []}
    removed, terminated = 0, []
    protected = {os.getpid(), *(p.pid for p in psutil.Process().parents())}
    for path in sorted(root.iterdir()):
        if not _PROCESS_RECORD.fullmatch(path.name):
            continue
        record = _read_process_record(path)
        if record["pid"] in protected:
            raise NativeRuntimeError(
                "Native process record targets its cleanup controller"
            )
        try:
            process = psutil.Process(record["pid"])
            if process.create_time() == record["created"]:
                _stop_process(process)
                terminated.append(process.pid)
        except psutil.NoSuchProcess:
            pass
        path.unlink()
        removed += 1
    _sync_directory(root)
    return {"records_removed": removed, "terminated_pids": terminated}


@dataclass(frozen=True)
class NativeProgramConfig:
    python: str
    timeout_seconds: float = 120.0
    memory_mb: int = 4096
    host_free_memory_mb: int = 1024
    output_bytes: int = 1048576
    request_bytes: int = 4194304
    source_bytes: int = 1048576
    file_bytes: int = 16777216
    scratch_mb: int = 128
    scratch_files: int = 256
    host_free_disk_mb: int = 4096

    def __post_init__(self):
        if not isinstance(self.python, str) or not Path(self.python).is_absolute():
            raise ValueError("python must be an absolute executable path")
        if not Path(self.python).is_file() or not os.access(self.python, os.X_OK):
            raise ValueError("Configured Python executable is unavailable")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not math.isfinite(self.timeout_seconds)
            or self.timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be positive and finite")
        for name in (
            "memory_mb",
            "host_free_memory_mb",
            "output_bytes",
            "request_bytes",
            "source_bytes",
            "file_bytes",
            "scratch_mb",
            "scratch_files",
            "host_free_disk_mb",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class NativeProgramResult:
    value: object | None
    candidate_error: str | None
    wall_seconds: float
    stderr: str = ""
    peak_rss_bytes: int = 0


def _literal(path):
    # Seatbelt paths need literal UTF-8; JSON's ASCII-only \u escapes do not match.
    return f"(literal {json.dumps(str(path), ensure_ascii=False)})"


def _profile(python: Path, software_roots: tuple[Path, ...], scratch: Path):
    roots = (*software_roots, scratch, Path("/System/Library"), Path("/usr/lib"))
    ancestors = {Path("/"), Path("/private"), Path("/private/var"), Path("/var")}
    for root in (*roots, python):
        ancestors.update(root.parents)
    return "\n".join(
        [
            "(version 1)",
            "(deny default)",
            f"(allow process-exec {_literal(python)})",
            "(allow process-info* (target self))",
            "(allow signal (target self))",
            # dyld opens the root directory before openat; this is not a subpath grant.
            '(allow file-read-data (literal "/"))',
            '(allow sysctl-read (sysctl-name-regex #"^hw\\.") '
            '(sysctl-name "kern.osrelease") (sysctl-name "kern.ostype") '
            '(sysctl-name "kern.osversion") (sysctl-name "kern.version") '
            '(sysctl-name "kern.hostname"))',
            "(allow file-read-metadata "
            + " ".join(_literal(p) for p in sorted(ancestors))
            + ")",
            "(allow file-read* "
            + " ".join(
                f"(subpath {json.dumps(str(p), ensure_ascii=False)})" for p in roots
            )
            + " "
            + " ".join(
                _literal(p)
                for p in ("/dev/null", "/dev/random", "/dev/urandom", "/etc/localtime")
            )
            + ")",
            f"(allow file-write* (subpath {json.dumps(str(scratch), ensure_ascii=False)}) "
            f"{_literal('/dev/null')})",
        ]
    )


def _environment(scratch):
    return {
        "PATH": "/usr/bin:/bin",
        "LANG": "en_US.UTF-8",
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "MPLCONFIGDIR": str(scratch / "mpl"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "JAX_PLATFORMS": "cpu",
        "XLA_FLAGS": "--xla_cpu_multi_thread_eigen=false --xla_force_host_platform_device_count=1",
    }


def _scratch_usage(directory, byte_limit, entry_limit):
    """Count logical regular-file bytes and all entries without following links.

    Directory/file/symlink entries all consume the count budget, preventing an
    empty-directory flood from making a watchdog scan unbounded. Hard links are
    conservatively counted per path; sparse files use logical, not allocated,
    bytes. FD-relative O_NOFOLLOW opens prevent a directory-to-symlink race from
    exposing another host directory to this privileged observer.
    """
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    pending = [os.open(directory, flags)]
    total_bytes = entries_seen = 0
    try:
        while pending:
            descriptor = pending.pop()
            try:
                with os.scandir(descriptor) as entries:
                    for entry in entries:
                        try:
                            status = os.stat(
                                entry.name, dir_fd=descriptor, follow_symlinks=False
                            )
                        except FileNotFoundError:
                            continue
                        entries_seen += 1
                        if entries_seen > entry_limit:
                            raise _CandidateFailure(
                                f"Candidate exceeded reactive scratch entry limit "
                                f"({entries_seen} > {entry_limit})"
                            )
                        if stat.S_ISREG(status.st_mode):
                            total_bytes += status.st_size
                            if total_bytes > byte_limit:
                                raise _CandidateFailure(
                                    f"Candidate exceeded reactive scratch byte limit "
                                    f"({total_bytes} > {byte_limit})"
                                )
                        elif stat.S_ISDIR(status.st_mode):
                            try:
                                child = os.open(entry.name, flags, dir_fd=descriptor)
                            except OSError as exc:
                                if exc.errno in (
                                    errno.ENOENT,
                                    errno.ENOTDIR,
                                    errno.ELOOP,
                                ):
                                    continue
                                raise
                            pending.append(child)
            finally:
                os.close(descriptor)
    finally:
        for descriptor in pending:
            os.close(descriptor)
    return total_bytes, entries_seen


class NativePythonRunner:
    def __init__(self, config: NativeProgramConfig, *, control_root=None):
        self._closed = False
        self._resources_released = False
        self._lifecycle_lock = threading.RLock()
        self._sessions = set()
        self._linux = None
        if sys.platform == "linux":
            from ._linux_sandbox import LinuxSandbox

            self._linux = LinuxSandbox()
        elif sys.platform != "darwin" or not Path("/usr/bin/sandbox-exec").is_file():
            raise NativeRuntimeError(
                "Native Python requires macOS Seatbelt or Linux bubblewrap"
            )
        self.config = config
        self.python = Path(config.python).resolve(strict=True)
        self.environment = Path(config.python).parent.parent.resolve()
        self.runtime = self.python.parent.parent
        sites = sorted(
            {
                path.resolve()
                for path in (self.environment / "lib").glob("python*/site-packages")
            }
        )
        if len(sites) != 1:
            raise NativeRuntimeError(
                "Python environment must expose exactly one site-packages directory"
            )
        self.site_packages = [sites[0]]
        # Read only directory entries, never execute .pth imports/editable hooks.
        for path in sorted(sites[0].glob("*.pth")):
            for line in path.read_text().splitlines():
                if line.startswith("/"):
                    dependency = Path(line).resolve(strict=True)
                    if dependency.name != "site-packages" or not dependency.is_dir():
                        # Source/editable paths are deliberately not runtime grants.
                        continue
                    if dependency not in self.site_packages:
                        self.site_packages.append(dependency)
        self.software_roots = (self.runtime, *self.site_packages)
        self._control_temporary = None
        if control_root is None:
            self._control_temporary = tempfile.TemporaryDirectory(
                prefix="diana-native-control-"
            )
            control_root = Path(self._control_temporary.name)
        self.control_root = _control_directory(control_root, create=True)
        if any(self.control_root.is_relative_to(root) for root in self.software_roots):
            raise NativeRuntimeError(
                "Native process registry cannot be candidate-readable software"
            )

    @property
    def identity(self):
        return {
            "schema": "alphadiana.native-python.v1",
            **asdict(self.config),
            "python_resolved": str(self.python),
            "software_roots": [str(path) for path in self.software_roots],
            "python_sha256": hashlib.sha256(self.python.read_bytes()).hexdigest(),
            "worker_sha256": hashlib.sha256(
                Path(__file__).with_name("_worker.py").read_bytes()
            ).hexdigest(),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "json_protocol_sha256": hashlib.sha256(
                Path(_json.__file__).read_bytes()
            ).hexdigest(),
            "isolation": self._linux.identity
            if self._linux is not None
            else "macos-seatbelt-deny-default-no-fork-no-network",
            "memory_enforcement": "reactive-rss-and-host-available-memory",
            "cpu_enforcement": "library-thread-environment-not-hard-core-cap",
            "scratch_enforcement": "reactive-bytes-entries-and-host-free-disk-no-kernel-quota",
            "scratch_accounting": "logical-regular-file-bytes-all-entries-no-symlink-traversal",
            "output_protocol": "bounded-untrusted-json-lines",
            "controller_cleanup": "private-pid-creation-registry-before-import-bootstrap-v1",
        }

    def preflight(self):
        with tempfile.TemporaryDirectory(
            prefix=".diana-canary-", dir=Path.home()
        ) as directory:
            canary = Path(directory) / "synthetic-not-a-credential"
            canary.write_text("constructed preflight sentinel")
            source = f"""
import os, socket
def denied(fn):
    try: fn()
    except (PermissionError, FileNotFoundError): return True
    return False
def connect():
    with socket.socket() as client: client.connect(('127.0.0.1', 9))
def symlink_read():
    os.symlink({str(canary)!r}, 'private-link')
    open('private-link').read()
def probe():
    return {{
        'private_read_denied': denied(lambda: open({str(canary)!r}).read()),
        'private_write_denied': denied(lambda: open({str(canary)!r}, 'w').close()),
        'private_symlink_read_denied': denied(symlink_read),
        'network_denied': denied(connect),
        'fork_denied': denied(os.fork),
        'parent_signal_denied': denied(lambda: os.kill(os.getppid(), 0)),
        'scratch_home': os.environ['HOME'] == os.getcwd(),
    }}
"""
            result = self.run(source, function="probe")
        if (
            result.candidate_error
            or not isinstance(result.value, dict)
            or len(result.value) != 7
            or not all(value is True for value in result.value.values())
        ):
            raise NativeRuntimeError(
                "Native isolation preflight failed: "
                + str(result.candidate_error or result.value)
            )
        return {**self.identity, "isolation_probe": result.value}

    def start(self, source, *, helper_sources=None, dispatch_module=None):
        # Initialization is bounded by the session deadline. Keep publication
        # atomic with close so no initialized candidate can miss owner cleanup.
        with self._lifecycle_lock:
            if self._closed:
                raise NativeRuntimeError("Native Python runner is closed")
            session = NativeProgramSession(
                self, source, helper_sources or {}, dispatch_module
            )
            if not session._released:
                self._sessions.add(session)
            return session

    def run(self, source, *, function, args=(), kwargs=None, helper_sources=None):
        with self.start(source, helper_sources=helper_sources) as session:
            return session.call(
                {"function": function, "args": list(args), "kwargs": kwargs or {}}
            )

    def close(self):
        """Release this runner's sessions and owned temporary resources only."""
        with self._lifecycle_lock:
            if self._resources_released:
                return
            self._closed = True
            for session in tuple(self._sessions):
                session.close()
            if self._linux is not None:
                self._linux.close()
            if self._control_temporary is not None:
                self._control_temporary.cleanup()
            self._resources_released = True


class NativeProgramSession:
    def __init__(self, runner, source, helper_sources, dispatch_module):
        self._runner = runner
        self.config = runner.config
        if (
            not isinstance(source, str)
            or len(source.encode()) > self.config.source_bytes
        ):
            raise ValueError("Candidate source must be bounded text")
        for name, content in helper_sources.items():
            if (
                not isinstance(name, str)
                or Path(name).name != name
                or not name.endswith(".py")
                or name in {"candidate.py", "worker.py", "sandbox.sb"}
                or not name[:-3].isidentifier()
                or not isinstance(content, str)
                or len(content.encode()) > self.config.source_bytes
            ):
                raise ValueError(
                    "Helpers must be bounded Python module source with simple filenames"
                )
        if (
            dispatch_module is not None
            and dispatch_module + ".py" not in helper_sources
        ):
            raise ValueError("dispatch_module must name an explicitly supplied helper")
        if (
            psutil.virtual_memory().available
            < self.config.host_free_memory_mb * 1024**2
        ):
            raise NativeRuntimeError("Host available memory fell below safety floor")
        if (
            psutil.disk_usage(tempfile.gettempdir()).free
            < self.config.host_free_disk_mb * 1024**2
        ):
            raise NativeRuntimeError(
                "Host scratch filesystem free space fell below safety floor"
            )
        self._temporary = tempfile.TemporaryDirectory(prefix="diana-native-")
        self.scratch = Path(self._temporary.name).resolve()
        self._closed = False
        self._released = False
        self._safety_error = None
        self._stop = threading.Event()
        self.peak_rss_bytes = 0
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._process = None
        self._record = None
        self._phase = "import"
        self.initialization_error = None
        self.terminal_candidate_error = None
        started = time.monotonic()
        self._deadline = started + self.config.timeout_seconds
        try:
            (self.scratch / "candidate.py").write_text(source)
            for name, content in helper_sources.items():
                (self.scratch / name).write_text(content)
            (self.scratch / "worker.py").write_bytes(
                Path(__file__).with_name("_worker.py").read_bytes()
            )
            (self.scratch / "sandbox.sb").write_text(
                _profile(runner.python, runner.software_roots, self.scratch)
            )
            try:
                self._check_scratch()
            except _CandidateFailure as exc:
                raise NativeRuntimeError(
                    "Trusted scratch setup exceeds configured quota"
                ) from exc
            arguments = [
                "-I",
                "-S",
                "-B",
                str(self.scratch / "worker.py"),
                json.dumps([str(path) for path in runner.site_packages]),
                dispatch_module or "",
                str(self.config.file_bytes),
            ]
            command = (
                runner._linux.command(
                    runner.python,
                    arguments,
                    readonly=runner.software_roots,
                    scratch=self.scratch,
                    environment=_environment(self.scratch),
                )
                if runner._linux is not None
                else [
                    "/usr/bin/sandbox-exec",
                    "-f",
                    str(self.scratch / "sandbox.sb"),
                    str(runner.python),
                    *arguments,
                ]
            )
            self._process = subprocess.Popen(
                command,
                cwd=self.scratch,
                env=_environment(self.scratch),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self._psroot = psutil.Process(self._process.pid)
            self._record = _register_process(runner.control_root, self._psroot)
            self._watchdog = threading.Thread(
                target=self._watch, name="native-candidate-guard", daemon=True
            )
            self._watchdog.start()
            for stream in (
                self._process.stdin,
                self._process.stdout,
                self._process.stderr,
            ):
                os.set_blocking(stream.fileno(), False)
            try:
                response = self._exchange(
                    b'{"start":true}\n',
                    self.config.timeout_seconds,
                    initialization=True,
                )
            except _CandidateFailure as exc:
                self.initialization_error = str(exc)
            else:
                if (
                    response.get("ready") is False
                    and response.get("kind") == "candidate"
                ):
                    self.initialization_error = str(response.get("error"))
                elif response.get("ready") is not True:
                    raise NativeRuntimeError(
                        "Candidate worker initialization failed: "
                        + str(response.get("error"))
                    )
            if self.initialization_error is None:
                self._phase = "idle"
            self._initialization_seconds = time.monotonic() - started
            if self.initialization_error is not None:
                self._release()
        except BaseException:
            self.close()
            raise

    def _kill(self):
        if self._process is not None:
            # The child initially inherits Diana's group but may call setsid().
            # The private controller registry, not PGID inheritance, owns cleanup.
            try:
                root = (
                    self._psroot
                    if hasattr(self, "_psroot")
                    else psutil.Process(self._process.pid)
                )
                _stop_process(root)
            except psutil.NoSuchProcess:
                pass

    def _check_scratch(self):
        if (
            psutil.disk_usage(self.scratch.parent).free
            < self.config.host_free_disk_mb * 1024**2
        ):
            raise NativeRuntimeError(
                "Host scratch filesystem free space fell below safety floor"
            )
        return _scratch_usage(
            self.scratch, self.config.scratch_mb * 1024**2, self.config.scratch_files
        )

    def _watch(self):
        while not self._stop.wait(0.05):
            try:
                group = [self._psroot, *self._psroot.children(recursive=True)]
                rss = 0
                for process in group:
                    try:
                        if process.is_running():
                            rss += process.memory_info().rss
                    except psutil.NoSuchProcess:
                        continue
                self.peak_rss_bytes = max(self.peak_rss_bytes, rss)
                if (
                    psutil.virtual_memory().available
                    < self.config.host_free_memory_mb * 1024**2
                ):
                    self._safety_error = NativeRuntimeError(
                        "Host available memory fell below safety floor"
                    )
                elif time.monotonic() >= self._deadline:
                    self._safety_error = self._deadline_failure()
                elif rss > self.config.memory_mb * 1024**2:
                    self._safety_error = _CandidateFailure(
                        "Candidate exceeded reactive RSS limit"
                    )
                if not self._safety_error:
                    self._check_scratch()
                if self._safety_error:
                    self._kill()
                    return
            except (NativeRuntimeError, _CandidateFailure) as exc:
                self._safety_error = exc
                self._kill()
                return
            except psutil.NoSuchProcess:
                return
            except (psutil.Error, OSError) as exc:
                self._safety_error = NativeRuntimeError(
                    f"Native resource observation failed ({type(exc).__name__})"
                )
                self._kill()
                return

    def _deadline_failure(self):
        if self._phase == "idle":
            return NativeRuntimeError(
                "Native session deadline expired while candidate idle; "
                "trusted verifier evaluation budget exhausted"
            )
        return _CandidateFailure("Candidate exceeded total session wall-time limit")

    def _exchange(self, payload, timeout, *, initialization=False):
        deadline = min(self._deadline, time.monotonic() + timeout)
        position = 0
        self._stderr.clear()
        with selectors.DefaultSelector() as selector:
            selector.register(self._process.stdout, selectors.EVENT_READ, "stdout")
            selector.register(self._process.stderr, selectors.EVENT_READ, "stderr")
            if payload:
                selector.register(self._process.stdin, selectors.EVENT_WRITE, "stdin")
            while True:
                if self._safety_error:
                    raise self._safety_error
                if b"\n" in self._stdout:
                    line, _, remainder = self._stdout.partition(b"\n")
                    self._stdout = bytearray(remainder)
                    try:
                        value = _json_value(bytes(line))
                    except (ValueError, UnicodeError, RecursionError) as exc:
                        raise NativeRuntimeError(
                            "Candidate RPC returned invalid bounded JSON"
                        ) from exc
                    if not isinstance(value, dict):
                        raise NativeRuntimeError(
                            "Candidate RPC envelope must be an object"
                        )
                    return value
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if time.monotonic() >= self._deadline:
                        raise self._deadline_failure()
                    raise _CandidateFailure("Candidate exceeded wall-time limit")
                events = selector.select(min(0.05, remaining))
                for key, _ in events:
                    if key.data == "stdin":
                        try:
                            position += os.write(
                                key.fileobj.fileno(),
                                payload[position : position + 65536],
                            )
                        except BrokenPipeError as exc:
                            raise NativeRuntimeError(
                                "Candidate closed RPC input"
                            ) from exc
                        if position == len(payload):
                            selector.unregister(key.fileobj)
                        continue
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        buffer = self._stdout if key.data == "stdout" else self._stderr
                        buffer.extend(chunk)
                        if len(buffer) > self.config.output_bytes:
                            raise _CandidateFailure(
                                "Candidate exceeded bounded output limit"
                            )
                if (
                    self._process.poll() is not None
                    and not events
                    and b"\n" not in self._stdout
                ):
                    # A watchdog kill can race the selector after the loop's
                    # first check. Preserve the cause instead of diagnosing EOF.
                    if self._safety_error:
                        raise self._safety_error
                    detail = self._stderr.decode(errors="replace")[-4000:]
                    error = NativeRuntimeError if initialization else _CandidateFailure
                    raise error(
                        f"Candidate exited ({self._process.returncode}) "
                        f"without RPC result: {detail}"
                    )

    def call(self, request, *, timeout_seconds=None):
        if self._closed:
            raise NativeRuntimeError("Candidate session is closed")
        if (
            psutil.virtual_memory().available
            < self.config.host_free_memory_mb * 1024**2
        ):
            self.close()
            raise NativeRuntimeError("Host available memory fell below safety floor")
        if (
            psutil.disk_usage(self.scratch.parent).free
            < self.config.host_free_disk_mb * 1024**2
        ):
            self.close()
            raise NativeRuntimeError(
                "Host scratch filesystem free space fell below safety floor"
            )
        if self.initialization_error is not None:
            return NativeProgramResult(
                None,
                self.initialization_error,
                self._initialization_seconds,
                self._stderr.decode(errors="replace"),
                self.peak_rss_bytes,
            )
        if self.terminal_candidate_error is not None:
            # This is the same failed execution, not a new candidate measurement.
            return NativeProgramResult(
                None,
                self.terminal_candidate_error,
                0.0,
                self._stderr.decode(errors="replace"),
                self.peak_rss_bytes,
            )
        # Observe an idle expiry before changing phase to RPC. A busy host's
        # watchdog may be late; verifier idle time must not become candidate fault.
        if self._phase == "idle" and time.monotonic() >= self._deadline:
            if self._safety_error is None:
                self._safety_error = self._deadline_failure()
            if isinstance(self._safety_error, NativeRuntimeError):
                error = self._safety_error
                self.close()
                raise error
        timeout = (
            self.config.timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (float, int))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("RPC timeout must be positive and finite")
        request_id = uuid.uuid4().hex
        payload = (
            json.dumps({"id": request_id, "request": request}, allow_nan=False).encode()
            + b"\n"
        )
        if len(payload) > self.config.request_bytes:
            raise ValueError("Candidate request exceeded bounded input limit")
        _json_value(payload)
        started = time.monotonic()
        try:
            self._check_scratch()
            self._phase = "rpc"
            response = self._exchange(payload, timeout)
            # Keep a failed RPC attributable while the watchdog observes cleanup.
            self._phase = "idle"
            self._check_scratch()
            if response.get("id") != request_id or set(response) != {
                "id",
                "value",
                "error",
            }:
                raise NativeRuntimeError(
                    "Candidate RPC response identity/schema mismatch"
                )
            if response["error"] is not None and not isinstance(response["error"], str):
                raise NativeRuntimeError("Candidate error must be text or null")
            return NativeProgramResult(
                response["value"],
                response["error"],
                time.monotonic() - started,
                self._stderr.decode(errors="replace"),
                self.peak_rss_bytes,
            )
        except _CandidateFailure as exc:
            self.terminal_candidate_error = str(exc)
            self._release()
            return NativeProgramResult(
                None,
                str(exc),
                time.monotonic() - started,
                self._stderr.decode(errors="replace"),
                self.peak_rss_bytes,
            )
        except NativeRuntimeError:
            self.close()
            raise

    def close(self):
        if self._closed and self._released:
            return
        self._closed = True
        self._release()

    def _release(self):
        with self._runner._lifecycle_lock:
            if self._released:
                return
            self._stop.set()
            self._kill()
            if self._process is not None:
                self._process.wait(timeout=5)
                for stream in (
                    self._process.stdin,
                    self._process.stdout,
                    self._process.stderr,
                ):
                    stream.close()
            if self._record is not None and self._record.exists():
                record = _read_process_record(self._record)
                if (
                    record["pid"] != self._psroot.pid
                    or record["created"] != self._psroot.create_time()
                ):
                    raise NativeRuntimeError(
                        "Native process registry identity changed before release"
                    )
                self._record.unlink()
                _sync_directory(self._runner.control_root)
            if hasattr(self, "_watchdog"):
                self._watchdog.join(timeout=1)
            self._temporary.cleanup()
            self._released = True
            self._runner._sessions.discard(self)

    def __enter__(self):
        return self

    def __exit__(self, exception_type, *_):
        if (
            exception_type is None
            and self._safety_error is None
            and self.terminal_candidate_error is None
            and self.initialization_error is None
            and time.monotonic() >= self._deadline
        ):
            self._safety_error = self._deadline_failure()
        self.close()
        if exception_type is None and isinstance(
            self._safety_error, NativeRuntimeError
        ):
            raise self._safety_error
