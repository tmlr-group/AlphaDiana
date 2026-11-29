"""Evaluator-owned restricted Python execution for measurement tools.

This module is deliberately independent from the Pi orchestration.  It can be
used directly by a runtime or through :class:`ToolServer`.  Every invocation
creates and removes a rootless Podman container. The sandbox owns its trusted
entrypoint source, mounts no host files, and always uses ``--network none``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import subprocess
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import ceil
from pathlib import Path
from typing import Any

from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphadiana.harness._native.invocation import remove_container

_IMAGE = r"^(?:sha256:|[^\s]+@sha256:)[0-9a-f]{64}$"
_DEFAULT_CODE_LIMIT = 64 * 1024
_DEFAULT_OUTPUT_LIMIT = 64 * 1024
_MAX_REQUEST_BYTES = 256 * 1024
_MAX_CONTEXT_BYTES = 1024 * 1024
_MAX_EVENT_BYTES = 64 * 1024
_MAX_EVENT_TOTAL_BYTES = 256 * 1024
_MAX_EVENTS = 128
_STOP_JOIN_TIMEOUT = 10.0


class PythonSandboxError(RuntimeError):
    """The sandbox configuration or Podman boundary is unusable."""


class _SandboxCancelled(Exception):
    """Internal signal used to interrupt an invocation during server shutdown."""


@dataclass(slots=True)
class _ActiveRun:
    cancel_event: threading.Event
    process: subprocess.Popen[bytes] | None = None
    container: str | None = None


@dataclass(frozen=True, slots=True)
class ToolRecord:
    """Bounded private bookkeeping for one tool invocation."""

    code_digest: str
    ok: bool
    result: object = None
    output: str = ""
    error: str | None = None
    truncated: bool = False
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "code_digest": self.code_digest,
            "ok": self.ok,
            "result": self.result,
            "output": self.output,
            "error": self.error,
            "truncated": self.truncated,
            "duration_seconds": self.duration_seconds,
        }

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]


class _BoundedCapture:
    __slots__ = ("data", "truncated")

    def __init__(self) -> None:
        self.data = bytearray()
        self.truncated = False


def _bounded_start_attached(
    cli: PodmanCLI,
    container: str,
    *,
    payload: str,
    timeout: float,
    limit: int,
    cancel_event: threading.Event | None = None,
    on_process: Any = None,
) -> tuple[int, bytes, bytes, bool]:
    """Drain both Podman pipes continuously while retaining bounded prefixes."""

    started = time.monotonic()
    deadline = started + timeout
    process = subprocess.Popen(
        [str(cli.binary), "start", "--attach", "--interactive", container],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if on_process is not None:
        on_process(process)
    streams = {"stdout": _BoundedCapture(), "stderr": _BoundedCapture()}

    def drain(name: str, stream: Any) -> None:
        capture = streams[name]
        while True:
            chunk = stream.read(16 * 1024)
            if not chunk:
                return
            remaining = limit - len(capture.data)
            if remaining > 0:
                capture.data.extend(chunk[:remaining])
            if len(chunk) > max(remaining, 0):
                capture.truncated = True

    readers = [
        threading.Thread(target=drain, args=(name, stream), daemon=True)
        for name, stream in (
            ("stdout", process.stdout),
            ("stderr", process.stderr),
        )
    ]
    for reader in readers:
        reader.start()

    def kill_and_wait() -> None:
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            # The process is only the Podman client; container cleanup in the
            # caller remains the final orphan prevention boundary.
            pass

    def write_payload() -> None:
        assert process.stdin is not None
        try:
            process.stdin.write(payload.encode())
            process.stdin.close()
        except (OSError, ValueError):
            # A timeout or a short-lived container closes the attach pipe while
            # this daemon writer is still sending the request.
            pass

    writer = threading.Thread(target=write_payload, daemon=True)
    writer.start()
    try:
        while process.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                kill_and_wait()
                raise _SandboxCancelled from None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                kill_and_wait()
                raise TimeoutError("Python sandbox execution timed out") from None
            try:
                process.wait(timeout=min(0.05, remaining))
            except subprocess.TimeoutExpired:
                continue
    finally:
        if on_process is not None:
            on_process(None)
        if writer.is_alive():
            kill_and_wait()
        writer.join(timeout=1)
        if writer.is_alive():
            kill_and_wait()
            writer.join(timeout=1)
        for reader in readers:
            reader.join(timeout=2)
    return (
        process.returncode,
        bytes(streams["stdout"].data),
        bytes(streams["stderr"].data),
        streams["stdout"].truncated or streams["stderr"].truncated,
    )


def _stable_context(value: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError("request_payload must be a mapping")
    try:
        encoded = json.dumps(dict(value), ensure_ascii=False, allow_nan=False)
        decoded = json.loads(encoded)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise TypeError("request_payload must be finite JSON") from exc
    if not isinstance(decoded, dict):
        raise TypeError("request_payload must encode an object")
    if len(encoded.encode()) > _MAX_CONTEXT_BYTES:
        raise ValueError("request_payload is too large")
    return decoded


class PythonSandbox:
    """Run untrusted verifier code in a fresh no-network container per call."""

    def __init__(
        self,
        image: str,
        timeout: float,
        request_payload: Mapping[str, object],
        *,
        output_limit: int = _DEFAULT_OUTPUT_LIMIT,
        code_limit: int = _DEFAULT_CODE_LIMIT,
        memory: str = "256m",
        pids_limit: int = 128,
        deadline: float | None = None,
        worker_source: str | None = None,
    ) -> None:
        import re

        if not isinstance(image, str) or re.fullmatch(_IMAGE, image) is None:
            raise ValueError("image must be an immutable SHA-256 reference")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise TypeError("timeout must be finite and positive")
        if not math.isfinite(float(timeout)) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if type(output_limit) is not int or output_limit < 1:
            raise ValueError("output_limit must be a positive integer")
        if type(code_limit) is not int or code_limit < 1:
            raise ValueError("code_limit must be a positive integer")
        if not isinstance(memory, str) or not memory.strip():
            raise ValueError("memory must be a non-empty Podman limit")
        if type(pids_limit) is not int or pids_limit < 1:
            raise ValueError("pids_limit must be a positive integer")
        if deadline is not None:
            if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
                raise TypeError("deadline must be finite")
            if not math.isfinite(float(deadline)):
                raise ValueError("deadline must be finite")
        self.image = image
        self.timeout = float(timeout)
        self.output_limit = output_limit
        self.code_limit = code_limit
        self.memory = memory
        self.pids_limit = pids_limit
        self.deadline = None if deadline is None else float(deadline)
        self._worker_source = (
            Path(__file__).with_name("restricted_python.py").read_text()
            if worker_source is None else worker_source
        )
        if not isinstance(self._worker_source, str) or not self._worker_source.strip():
            raise ValueError("worker_source must be nonempty trusted Python source")
        self._context = _stable_context(request_payload)
        self._records: list[ToolRecord] = []
        self._record_lock = threading.Lock()
        self._active: dict[str, _ActiveRun] = {}
        self._active_lock = threading.Lock()

    @property
    def request_payload(self) -> dict[str, object]:
        """Return a fresh copy of the exact context sent to the tool process."""

        return json.loads(json.dumps(self._context, ensure_ascii=False, allow_nan=False))

    @property
    def records(self) -> tuple[ToolRecord, ...]:
        with self._record_lock:
            return tuple(self._records)

    def run(self, code: str, *, deadline: float | None = None) -> dict[str, object]:
        started = time.monotonic()
        digest = hashlib.sha256(code.encode() if isinstance(code, str) else b"").hexdigest()
        if deadline is not None:
            if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
                raise TypeError("deadline must be finite")
            if not math.isfinite(float(deadline)):
                raise ValueError("deadline must be finite")
        effective_deadline = self.deadline
        if deadline is not None:
            effective_deadline = (
                float(deadline)
                if effective_deadline is None
                else min(effective_deadline, float(deadline))
            )
        run_timeout = self.timeout
        if effective_deadline is not None:
            run_timeout = min(run_timeout, effective_deadline - started)
        if run_timeout <= 0:
            return self._finish(
                digest,
                {"ok": False, "error": "python_tool_timeout"},
                started,
            )
        if not isinstance(code, str) or not code.strip():
            return self._finish(
                digest,
                {"ok": False, "error": "python_code_invalid"},
                started,
            )
        if len(code.encode()) > self.code_limit:
            return self._finish(
                digest,
                {"ok": False, "error": "python_code_too_large"},
                started,
            )

        state = _ActiveRun(threading.Event())
        run_id = secrets.token_hex(16)
        with self._active_lock:
            self._active[run_id] = state
        try:
            return self._run_container(
                code,
                digest,
                started,
                state,
                run_timeout,
            )
        finally:
            with self._active_lock:
                self._active.pop(run_id, None)

    def cancel_all(self) -> None:
        """Cancel active calls; each call's ``finally`` removes its container."""

        with self._active_lock:
            active = tuple(self._active.values())
            for state in active:
                state.cancel_event.set()
            processes = tuple(state.process for state in active if state.process is not None)
        for process in processes:
            if process is not None and process.poll() is None:
                try:
                    process.kill()
                except (OSError, ProcessLookupError):
                    pass

    def _run_container(
        self,
        code: str,
        digest: str,
        started: float,
        state: _ActiveRun,
        timeout: float,
    ) -> dict[str, object]:
        cli = PodmanCLI(default_timeout=timeout)
        name = f"alphahebe-python-{secrets.token_hex(12)}"
        payload = json.dumps(
            {"code": code, "context": self._context},
            ensure_ascii=False,
            allow_nan=False,
        )
        container: str | None = None
        response: Mapping[str, object] = {
            "ok": False,
            "error": "python_sandbox_container_error",
        }
        truncated = False
        cleanup_failed = False
        create_attempted = False
        try:
            if state.cancel_event.is_set():
                raise _SandboxCancelled
            if not cli.rootless():
                response = {"ok": False, "error": "python_sandbox_requires_rootless_podman"}
            else:
                create_attempted = True
                container = cli.create(
                    self.image,
                    name=name,
                    command=["/opt/runtime/bin/python", "-c", self._worker_source],
                    user="1000:1000",
                    workdir="/work",
                    network="none",
                    volumes=[],
                    env={
                        "HOME": "/tmp/home",
                        "PYTHONDONTWRITEBYTECODE": "1",
                        "ALPHAHEBE_CPU_SECONDS": str(max(1, ceil(timeout))),
                    },
                    extra_args=[
                        "--pull=never",
                        "--http-proxy=false",
                        "--interactive",
                        "--read-only",
                        "--stop-timeout=0",
                        "--cap-drop=ALL",
                        "--security-opt=no-new-privileges",
                        f"--pids-limit={self.pids_limit}",
                        f"--memory={self.memory}",
                        "--ulimit=nofile=64:64",
                        "--tmpfs=/work:rw,mode=1777",
                        "--tmpfs=/tmp:rw,mode=1777",
                        "--label",
                        "alphahebe.measurement=python-tool",
                        "--label",
                        f"alphahebe.measurement.id={name}",
                    ],
                    timeout=min(30.0, timeout),
                )
                state.container = container
                if not container:
                    response = {"ok": False, "error": "python_sandbox_container_error"}
                elif state.cancel_event.is_set():
                    raise _SandboxCancelled
                else:
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        raise TimeoutError("Python sandbox execution timed out")
                    returncode, stdout, _stderr, truncated = _bounded_start_attached(
                        cli,
                        container,
                        payload=payload,
                        timeout=remaining,
                        limit=self.output_limit,
                        cancel_event=state.cancel_event,
                        on_process=self._set_process(state),
                    )
                    if state.cancel_event.is_set():
                        raise _SandboxCancelled
                    if truncated:
                        response = {"ok": False, "error": "python_tool_output_limit"}
                    elif returncode != 0:
                        # Podman reserves 125--127 for daemon/exec failures;
                        # another exit status came from the tool process (for
                        # example, a candidate calling os._exit()).
                        error = (
                            "python_sandbox_container_error"
                            if returncode in {125, 126, 127}
                            else "python_execution_error"
                        )
                        response = {"ok": False, "error": error}
                    else:
                        try:
                            parsed = json.loads(stdout.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
                            parsed = {"ok": False, "error": "python_tool_protocol_error"}
                        if not isinstance(parsed, dict) or type(parsed.get("ok")) is not bool:
                            parsed = {"ok": False, "error": "python_tool_protocol_error"}
                        response = parsed
        except _SandboxCancelled:
            response = {"ok": False, "error": "python_tool_cancelled"}
        except TimeoutError:
            response = {"ok": False, "error": "python_tool_timeout"}
        except PodmanError:
            response = {"ok": False, "error": "python_sandbox_container_error"}
        except (OSError, subprocess.SubprocessError):
            response = {"ok": False, "error": "python_sandbox_unavailable"}
        finally:
            if container:
                try:
                    remove_container(cli, container)
                except Exception:
                    cleanup_failed = True
            elif create_attempted:
                # ``podman create`` can time out after allocating a named
                # container but before returning its ID.  Recover that ID by
                # the unique evaluator-owned label and remove it as well.
                cleanup_cli = PodmanCLI(default_timeout=min(5.0, timeout))
                try:
                    leaked = cleanup_cli.list_ids(labels={"alphahebe.measurement.id": name})
                except Exception:
                    cleanup_failed = True
                else:
                    for leaked_container in leaked:
                        try:
                            remove_container(cleanup_cli, leaked_container)
                        except Exception:
                            cleanup_failed = True
            state.container = None
            state.process = None
        if cleanup_failed:
            response = {"ok": False, "error": "python_sandbox_cleanup_error"}
            truncated = False
        return self._finish(digest, response, started, truncated=truncated)

    @staticmethod
    def _set_process(state: _ActiveRun) -> Any:
        def update(process: subprocess.Popen[bytes] | None) -> None:
            state.process = process
            if process is not None and state.cancel_event.is_set() and process.poll() is None:
                try:
                    process.kill()
                except (OSError, ProcessLookupError):
                    pass

        return update

    def _finish(
        self,
        digest: str,
        response: Mapping[str, object],
        started: float,
        *,
        truncated: bool = False,
    ) -> dict[str, object]:
        result = dict(response)
        output = result.get("output", "")
        if not isinstance(output, str):
            output = ""
        if len(output.encode()) > self.output_limit:
            output = output.encode()[: self.output_limit].decode("utf-8", "replace")
            truncated = True
            result = {"ok": False, "error": "python_tool_output_limit"}
        else:
            result["output"] = output
        duration = max(0.0, time.monotonic() - started)
        self._record(
            digest,
            result,
            duration,
            truncated=truncated or result.get("output_truncated") is True,
        )
        return result

    def _record(
        self,
        digest: str,
        result: Mapping[str, object],
        duration_seconds: float,
        *,
        truncated: bool,
    ) -> None:
        output = result.get("output", "")
        output = output if isinstance(output, str) else ""
        error = result.get("error")
        record = ToolRecord(
            code_digest=digest,
            ok=result.get("ok") is True,
            result=result.get("result"),
            output=output,
            error=error if isinstance(error, str) else None,
            truncated=truncated or result.get("output_truncated") is True,
            duration_seconds=max(0.0, duration_seconds),
        )
        with self._record_lock:
            self._records.append(record)


class ToolServer:
    """Authenticated host-local HTTP bridge for one fixed solver request."""

    def __init__(
        self,
        image: str | PythonSandbox | None = None,
        timeout: float = 30.0,
        request_payload: Mapping[str, object] | None = None,
        *,
        sandbox: PythonSandbox | Any | None = None,
        output_limit: int = _DEFAULT_OUTPUT_LIMIT,
        code_limit: int = _DEFAULT_CODE_LIMIT,
        max_calls: int | None = None,
        deadline: float | None = None,
    ) -> None:
        if sandbox is not None:
            self.sandbox = sandbox
        elif isinstance(image, PythonSandbox):
            self.sandbox = image
        else:
            if image is None or request_payload is None:
                raise TypeError("ToolServer requires image and request_payload")
            self.sandbox = PythonSandbox(
                image,
                timeout,
                request_payload,
                output_limit=output_limit,
                code_limit=code_limit,
                deadline=deadline,
            )
        if max_calls is not None and (type(max_calls) is not int or max_calls < 1):
            raise ValueError("max_calls must be a positive integer")
        if deadline is not None:
            if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
                raise TypeError("deadline must be finite")
            if not math.isfinite(float(deadline)):
                raise ValueError("deadline must be finite")
        self._max_calls = max_calls
        self._deadline = None if deadline is None else float(deadline)
        self._call_count = 0
        self._call_lock = threading.Lock()
        self._active_calls: set[threading.Thread] = set()
        self._active_calls_lock = threading.Lock()
        self._stopping = False
        self._session_token = secrets.token_urlsafe(32)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.events: list[dict[str, object]] = []
        self._event_lock = threading.Lock()
        self._event_bytes = 0

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("tool server has not started")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def session_token(self) -> str:
        return self._session_token

    @property
    def records(self) -> tuple[ToolRecord, ...]:
        return tuple(self.sandbox.records)

    def start(self) -> ToolServer:
        if self._server is not None:
            return self
        with self._active_calls_lock:
            self._stopping = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "AlphaHebeMeasurementTool/1"
            sys_version = ""

            def log_message(self, _format: str, *_args: object) -> None:
                return None

            def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
                if self.path == "/event":
                    owner._handle_event(self)
                    return
                if self.path != "/tool/python":
                    owner._reply(self, 404, {"ok": False, "error": "unknown_tool"})
                    return
                if not hmac.compare_digest(
                    self.headers.get("X-Measurement-Session", ""),
                    owner.session_token,
                ):
                    owner._reply(self, 401, {"ok": False, "error": "unauthorized"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if length < 0 or length > _MAX_REQUEST_BYTES:
                    owner._reply(self, 413, {"ok": False, "error": "request_too_large"})
                    return
                try:
                    payload = json.loads(self.rfile.read(length))
                    if (
                        not isinstance(payload, dict)
                        or set(payload) != {"code"}
                        or not isinstance(payload["code"], str)
                    ):
                        raise ValueError("invalid tool payload")
                    result = owner.run(payload["code"])
                except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                    owner._reply(self, 400, {"ok": False, "error": "invalid_tool_payload"})
                    return
                except Exception:
                    owner._reply(self, 200, {"ok": False, "error": "python_tool_error"})
                    return
                owner._reply(self, 200, result)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        try:
            self._thread.start()
        except BaseException:
            self._server.server_close()
            self._server = self._thread = None
            raise
        return self

    def stop(self) -> None:
        with self._active_calls_lock:
            self._stopping = True
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        cancel_all = getattr(self.sandbox, "cancel_all", None)
        if callable(cancel_all):
            cancel_all()
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=_STOP_JOIN_TIMEOUT)
        # A request can have passed _enter_call immediately before stop set
        # _stopping.  Cancel again after the listener is closed to catch the
        # corresponding sandbox invocation before waiting for its handler.
        if callable(cancel_all):
            cancel_all()
        deadline = time.monotonic() + _STOP_JOIN_TIMEOUT
        while True:
            with self._active_calls_lock:
                active = tuple(self._active_calls)
            if not active:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PythonSandboxError(
                    "active measurement tool calls did not terminate during shutdown"
                )
            for active_thread in active:
                if active_thread is not threading.current_thread():
                    active_thread.join(timeout=min(remaining, 0.1))

    close = stop

    def __enter__(self) -> ToolServer:
        return self.start()

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.stop()

    def run(self, code: str) -> dict[str, object]:
        current = threading.current_thread()
        with self._active_calls_lock:
            if self._stopping:
                return {"ok": False, "error": "python_tool_server_stopped"}
            self._active_calls.add(current)
        try:
            if self._max_calls is not None:
                with self._call_lock:
                    if self._call_count >= self._max_calls:
                        digest = hashlib.sha256(
                            code.encode() if isinstance(code, str) else b""
                        ).hexdigest()
                        response = {"ok": False, "error": "python_tool_call_limit"}
                        if isinstance(self.sandbox, PythonSandbox):
                            self.sandbox._record(digest, response, 0.0, truncated=False)
                        return response
                    self._call_count += 1
            if isinstance(self.sandbox, PythonSandbox):
                return self.sandbox.run(code, deadline=self._deadline)
            if self._deadline is not None and time.monotonic() >= self._deadline:
                return {"ok": False, "error": "python_tool_timeout"}
            return self.sandbox.run(code)
        finally:
            with self._active_calls_lock:
                self._active_calls.discard(current)

    def _handle_event(self, handler: BaseHTTPRequestHandler) -> None:
        if not hmac.compare_digest(
            handler.headers.get("X-Measurement-Session", ""),
            self.session_token,
        ):
            self._reply(handler, 401, {"ok": False, "error": "unauthorized"})
            return
        try:
            length = int(handler.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if length < 0 or length > _MAX_EVENT_BYTES:
            self._reply(handler, 413, {"ok": False, "error": "event_too_large"})
            return
        try:
            event = json.loads(handler.rfile.read(length))
            if not isinstance(event, dict):
                raise ValueError("event must be an object")
            encoded = json.dumps(event, ensure_ascii=False, allow_nan=False).encode()
            if len(encoded) > _MAX_EVENT_BYTES:
                raise OverflowError("event is too large")
        except (ValueError, OverflowError, UnicodeDecodeError, json.JSONDecodeError):
            self._reply(handler, 400, {"ok": False, "error": "invalid_event"})
            return
        with self._event_lock:
            if (
                len(self.events) < _MAX_EVENTS
                and self._event_bytes + len(encoded) <= _MAX_EVENT_TOTAL_BYTES
            ):
                self.events.append(event)
                self._event_bytes += len(encoded)
        self._reply(handler, 200, {"ok": True})

    @staticmethod
    def _reply(
        handler: BaseHTTPRequestHandler,
        status: int,
        payload: Mapping[str, object],
    ) -> None:
        try:
            encoded = json.dumps(dict(payload), ensure_ascii=False, allow_nan=False).encode()
        except (TypeError, ValueError):
            status = 500
            encoded = b'{"ok":false,"error":"tool_response_invalid"}'
        if len(encoded) > _DEFAULT_OUTPUT_LIMIT:
            status = 500
            encoded = b'{"ok":false,"error":"tool_response_too_large"}'
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(encoded)))
        handler.end_headers()
        try:
            handler.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            pass


__all__ = ["PythonSandbox", "PythonSandboxError", "ToolRecord", "ToolServer"]
