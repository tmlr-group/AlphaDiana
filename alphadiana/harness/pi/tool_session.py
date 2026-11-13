"""One task's owned MCP process, explicit grants, bounded calls and Pi endpoint.

Scientific execution remains in the declared MCP provider. The official MCP SDK
owns stdio shutdown; this owner closes the endpoint, client and worker together.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import hmac
import json
import math
import os
import secrets
import threading
import time
import uuid
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def validate_tool_session(config):
    if not isinstance(config, dict) or set(config) - {
        "server",
        "tool_ids",
        "max_calls",
        "call_timeout_s",
        "startup_timeout_s",
        "max_request_bytes",
        "max_result_bytes",
        "files",
    }:
        raise ValueError("invalid Pi tool_session settings")
    server = config.get("server")
    if not isinstance(server, dict) or set(server) - {"command", "args", "env", "cwd"}:
        raise ValueError("tool_session requires one operator-owned stdio server")
    command = server.get("command")
    if (
        not isinstance(command, str)
        or not Path(command).is_absolute()
        or not Path(command).is_file()
        or not os.access(command, os.X_OK)
    ):
        raise ValueError("MCP command must be an absolute installed executable")
    if not isinstance(server.get("args", []), list) or any(
        not isinstance(v, str) for v in server.get("args", [])
    ):
        raise ValueError("MCP args must be explicit strings")
    env = server.get("env", {})
    if not isinstance(env, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in env.items()
    ):
        raise ValueError("MCP environment must contain string bindings")
    if "cwd" in server and (
        not isinstance(server["cwd"], str)
        or not Path(server["cwd"]).is_absolute()
        or not Path(server["cwd"]).is_dir()
    ):
        raise ValueError("MCP cwd must be an existing absolute directory")
    ids = config.get("tool_ids")
    if (
        not isinstance(ids, list)
        or not ids
        or any(not isinstance(v, str) or not v.strip() for v in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("tool_session requires unique allowed tool_ids")
    for key, default in (
        ("max_calls", 50),
        ("max_request_bytes", 1048576),
        ("max_result_bytes", 1048576),
    ):
        if type(config.get(key, default)) is not int or config.get(key, default) < 1:
            raise ValueError(f"{key} must be a positive integer")
    for key, default in (("call_timeout_s", 30), ("startup_timeout_s", 15)):
        value = config.get(key, default)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be positive and finite")
    files = config.get("files", [])
    if not isinstance(files, list):
        raise ValueError("tool_session files must be explicit bindings")
    for ref in files:
        if (
            not isinstance(ref, dict)
            or set(ref) != {"path", "sha256"}
            or not isinstance(ref["path"], str)
            or not Path(ref["path"]).is_absolute()
        ):
            raise ValueError("tool_session files require absolute path and SHA256")
        digest = ref["sha256"]
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ValueError("tool_session file digest must be lowercase SHA256")


class ToolSessionError(RuntimeError):
    error_type = "native_tool_session"

    def __init__(self, message, receipt):
        from alphadiana.harness.base import AgentResponse

        super().__init__(message)
        self.partial_response = AgentResponse(
            answer=None,
            finish_reason="tool_session_failure",
            metadata={"mcp_tool_session": receipt},
        )


class TaskToolSession:
    def __init__(
        self, config, *, task_id, tool_ids, local=True, remaining_timeout=None
    ):
        validate_tool_session(config)
        if (
            not isinstance(tool_ids, list)
            or not tool_ids
            or any(not isinstance(v, str) for v in tool_ids)
            or len(set(tool_ids)) != len(tool_ids)
            or not set(tool_ids) <= set(config["tool_ids"])
        ):
            raise ValueError(
                "task mcp_tool_grants must explicitly select allowed tools"
            )
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("MCP tool session requires task identity")
        self.config = copy.deepcopy(config)
        self.tool_ids = tuple(tool_ids)
        self.local = local
        self.session_id = uuid.uuid4().hex
        self.key = secrets.token_urlsafe(32)
        self.deadline = (
            None
            if remaining_timeout is None
            else time.monotonic() + max(0, remaining_timeout)
        )
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._task = None
        self._loop = self._stop = self._session = None
        self._worker = self._http_thread = self._http = None
        self._failure = None
        self._catalog = []
        self._validators = {}
        self._replies = {}
        self._closing = False
        self._attempts = 0
        self._receipt = {
            "schema": "alphadiana.mcp-tool-session.v1",
            "task_id": task_id,
            "session_id": self.session_id,
            "status": "starting",
            "client_ready": False,
            "tool_ids": list(tool_ids),
            "max_calls": config.get("max_calls", 50),
            "attempts": 0,
            "actual_calls": 0,
            "successful_calls": 0,
            "failed_calls": 0,
            "replayed_calls": 0,
            "calls": [],
            "input_digests": [r["sha256"] for r in config.get("files", [])],
        }
        server = config["server"]
        self._receipt["server_identity"] = _digest(
            {
                "command": server["command"],
                "args": server.get("args", []),
                "env_names": sorted(server.get("env", {})),
                "cwd": server.get("cwd"),
            }
        )

    @property
    def credentials(self):
        from alphadiana.results.store import _looks_sensitive_key

        return (self.key,) + tuple(
            v
            for k, v in self.config["server"].get("env", {}).items()
            if _looks_sensitive_key(k) or k.lower() == "token"
        )

    def _sanitize(self, value, *, sensitive_fields=True):
        from alphadiana.harness._native.evidence import redact_payload

        return redact_payload(
            value, credentials=self.credentials, sensitive_fields=sensitive_fields
        )

    def _check_files(self):
        from alphacore.storage import read_bytes

        for ref in self.config.get("files", []):
            path = Path(ref["path"])
            payload = read_bytes(path.parent, path.name, limit=32 * 1024 * 1024)
            if hashlib.sha256(payload).hexdigest() != ref["sha256"]:
                raise ValueError("MCP bound configuration changed")

    def _remaining(self, maximum):
        return (
            maximum
            if self.deadline is None
            else max(0, min(maximum, self.deadline - time.monotonic()))
        )

    def __enter__(self):
        try:
            self._check_files()
            self._worker = threading.Thread(
                target=self._worker_main, name="diana-mcp-client", daemon=True
            )
            self._worker.start()
            if not self._ready.wait(
                self._remaining(self.config.get("startup_timeout_s", 15)) + 1
            ):
                self._failure = "startup_timeout"
            if self._failure:
                raise RuntimeError("MCP startup failed")
            self._start_http()
            self._receipt["status"] = "running"
            return self
        except BaseException as exc:
            self._failure = self._failure or "startup_failure"
            self.close()
            if not isinstance(exc, Exception):
                raise
            raise ToolSessionError(
                "Pi tool session could not initialize", self.receipt()
            ) from None

    def __exit__(self, *args):
        self.close()

    def _worker_main(self):
        try:
            asyncio.run(self._serve())
        except BaseException:
            self._failure = self._failure or "mcp_transport_failure"
        finally:
            self._ready.set()

    async def _serve(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from jsonschema import Draft202012Validator

        self._loop = asyncio.get_running_loop()
        self._task = asyncio.current_task()
        self._stop = asyncio.Event()
        cfg = self.config["server"]
        args = [
            self.session_id if v == "{task_session_id}" else v
            for v in cfg.get("args", [])
        ]
        with open(os.devnull, "w") as errors:
            async with stdio_client(
                StdioServerParameters(
                    command=cfg["command"],
                    args=args,
                    env=cfg.get("env"),
                    cwd=cfg.get("cwd"),
                ),
                errlog=errors,
            ) as streams:
                async with ClientSession(*streams) as client:
                    self._session = client

                    async def initialize():
                        info = await client.initialize()
                        tools = []
                        cursor = None
                        while True:
                            page = await client.list_tools(cursor=cursor)
                            tools.extend(page.tools)
                            cursor = page.nextCursor
                            if cursor is None:
                                break
                        by_id = {t.name: t for t in tools}
                        if len(by_id) != len(tools) or not set(self.tool_ids) <= set(
                            by_id
                        ):
                            raise ValueError("MCP catalog does not satisfy task grants")
                        for name in self.tool_ids:
                            tool = by_id[name]
                            schema = tool.inputSchema
                            _local_refs_only(schema)
                            Draft202012Validator.check_schema(schema)
                            self._validators[name] = Draft202012Validator(schema)
                            descriptor = {
                                "name": name,
                                "description": tool.description or name,
                                "inputSchema": schema,
                            }
                            if (
                                self._sanitize(descriptor, sensitive_fields=False)
                                != descriptor
                            ):
                                raise ValueError(
                                    "MCP catalog contains a provider credential"
                                )
                            self._catalog.append(copy.deepcopy(descriptor))
                        if len(json.dumps(self._catalog).encode()) > self.config.get(
                            "max_result_bytes", 1048576
                        ):
                            raise ValueError("MCP catalog exceeds result budget")
                        self._receipt["server_info"] = self._sanitize(
                            info.serverInfo.model_dump(mode="json")
                        )
                        self._receipt["catalog"] = copy.deepcopy(self._catalog)
                        self._receipt["catalog_redacted"] = (
                            self._sanitize(self._catalog) != self._catalog
                        )
                        self._receipt["catalog_sha256"] = _digest(self._catalog)

                    await asyncio.wait_for(
                        initialize(),
                        self._remaining(self.config.get("startup_timeout_s", 15)),
                    )
                    self._ready.set()
                    await self._stop.wait()

    def receipt(self):
        return self._sanitize(copy.deepcopy(self._receipt))

    def _reply(self, *, result=None, error=None):
        return {
            "result": result,
            "error": error,
            "remaining_calls": max(
                0, self.config.get("max_calls", 50) - self._attempts
            ),
        }

    def call(self, call_id, name, arguments):
        with self._lock:
            if self._closing or self._failure:
                return self._reply(error="tool_session_unavailable")
            self._attempts += 1
            self._receipt["attempts"] = self._attempts
            if self._attempts > self.config.get("max_calls", 50):
                # Keep the retained evidence bounded even if an authenticated
                # client keeps sending requests after the tools are disabled.
                return self._reply(error="tool_budget_exhausted")
            entry = {
                "call_id": call_id if isinstance(call_id, str) else None,
                "name": name if isinstance(name, str) else None,
                "arguments": self._sanitize(arguments),
                "actual_invoked": False,
            }
            self._receipt["calls"].append(entry)
            started = time.monotonic()
            try:
                try:
                    encoded_arguments = json.dumps(arguments, allow_nan=False).encode()
                except (ValueError, TypeError):
                    entry.update(
                        arguments=None,
                        status="rejected",
                        reason="invalid_or_changed_input",
                    )
                    return self._reply(error="invalid_or_changed_input")
                if (
                    not isinstance(call_id, str)
                    or not 1 <= len(call_id) <= 256
                    or not isinstance(name, str)
                    or not isinstance(arguments, dict)
                ):
                    entry.update(status="rejected", reason="invalid_request")
                    return self._reply(error="invalid_request")
                request_id = _digest([name, arguments])
                if len(encoded_arguments) > self.config.get(
                    "max_request_bytes", 1048576
                ):
                    entry.update(status="rejected", reason="request_exceeds_budget")
                    return self._reply(error="request_exceeds_budget")
                if call_id in self._replies:
                    previous, reply = self._replies[call_id]
                    if request_id != previous:
                        entry.update(status="rejected", reason="call_identity_changed")
                        return self._reply(error="call_identity_changed")
                    self._receipt["replayed_calls"] += 1
                    entry.update(status="replayed", result_sha256=_digest(reply))
                    return self._reply(result=copy.deepcopy(reply))
                if name not in self._validators:
                    entry.update(status="rejected", reason="tool_not_granted")
                    return self._reply(error="tool_not_granted")
                try:
                    valid = self._validators[name].is_valid(arguments)
                except Exception:
                    self._failure = "invalid_tool_schema"
                    entry.update(status="rejected", reason="invalid_tool_schema")
                    return self._reply(error="invalid_tool_schema")
                if not valid:
                    entry.update(status="rejected", reason="invalid_arguments")
                    return self._reply(error="invalid_arguments")
                try:
                    self._check_files()
                except (ValueError, OSError):
                    self._failure = "bound_input_changed"
                    entry.update(status="rejected", reason="invalid_or_changed_input")
                    return self._reply(error="invalid_or_changed_input")
                budget = self._remaining(self.config.get("call_timeout_s", 30))
                if budget <= 0:
                    entry.update(status="rejected", reason="task_deadline_exhausted")
                    return self._reply(error="task_deadline_exhausted")
                entry["actual_invoked"] = True
                self._receipt["actual_calls"] += 1

                async def invoke():
                    result = await asyncio.wait_for(
                        self._session.call_tool(
                            name,
                            arguments,
                            read_timeout_seconds=timedelta(seconds=budget),
                            meta={
                                "diana_call_id": call_id,
                                "diana_task_id": self._receipt["task_id"],
                            },
                        ),
                        budget,
                    )
                    return result.model_dump(
                        mode="json", by_alias=True, exclude_none=True
                    )

                future = asyncio.run_coroutine_threadsafe(invoke(), self._loop)
                try:
                    native = future.result(timeout=budget + 0.2)
                except BaseException:
                    future.cancel()
                    self._failure = "tool_call_outcome_unknown"
                    entry.update(
                        status="outcome_unknown", reason="mcp_call_failed_or_timed_out"
                    )
                    return self._reply(error="mcp_call_failed_or_timed_out")
                try:
                    payload = json.dumps(native, allow_nan=False).encode()
                except (ValueError, TypeError):
                    self._failure = "invalid_tool_result"
                    entry.update(status="failed", reason="invalid_tool_result")
                    return self._reply(error="invalid_tool_result")
                if len(payload) > self.config.get("max_result_bytes", 1048576):
                    self._failure = "tool_result_exceeds_budget"
                    entry.update(
                        status="failed",
                        reason="tool_result_exceeds_budget",
                        native_result_sha256=hashlib.sha256(payload).hexdigest(),
                    )
                    return self._reply(error="tool_result_exceeds_budget")
                # Forward scientific payloads unchanged except exact known
                # credentials. Persistence policy applies to the receipt only.
                result = self._sanitize(native, sensitive_fields=False)
                failed = result.get("isError", False)
                self._receipt["failed_calls" if failed else "successful_calls"] += 1
                entry.update(
                    status="tool_error" if failed else "completed",
                    result=self._sanitize(result),
                    result_redacted=self._sanitize(result) != result,
                    result_sha256=_digest(result),
                )
                self._replies[call_id] = (request_id, copy.deepcopy(result))
                return self._reply(result=result)
            except (ValueError, TypeError):
                entry.update(status="rejected", reason="invalid_or_changed_input")
                return self._reply(error="invalid_or_changed_input")
            finally:
                entry["elapsed_seconds"] = time.monotonic() - started

    def _start_http(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def setup(self):
                super().setup()
                self.connection.settimeout(5)

            def reply(self, status, value):
                data = json.dumps(value, allow_nan=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def authorized(self):
                return hmac.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + owner.key
                )

            def do_GET(self):
                if not self.authorized():
                    return self.reply(401, {"error": "unauthorized"})
                if self.path != "/tools":
                    return self.reply(404, {"error": "not_found"})
                return self.reply(
                    200,
                    {
                        "tools": owner._catalog,
                        "catalog_sha256": owner._receipt["catalog_sha256"],
                    },
                )

            def do_POST(self):
                if not self.authorized():
                    return self.reply(401, {"error": "unauthorized"})
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if not 0 <= size <= owner.config.get("max_request_bytes", 1048576):
                        raise ValueError()
                    request = json.loads(self.rfile.read(size))
                    if not isinstance(request, dict):
                        raise ValueError()
                except (ValueError, TimeoutError):
                    return self.reply(400, {"error": "invalid_request"})
                if self.path == "/ready":
                    if (
                        request.get("tool_ids") != list(owner.tool_ids)
                        or request.get("catalog_sha256")
                        != owner._receipt["catalog_sha256"]
                    ):
                        owner._failure = "pi_tool_registration_mismatch"
                        return self.reply(400, {"error": "tool_registration_mismatch"})
                    owner._receipt["client_ready"] = True
                    return self.reply(200, {"ok": True})
                if self.path != "/call":
                    return self.reply(404, {"error": "not_found"})
                return self.reply(
                    200,
                    owner.call(
                        request.get("call_id"),
                        request.get("name"),
                        request.get("arguments"),
                    ),
                )

        self._http = ThreadingHTTPServer(
            ("127.0.0.1" if self.local else "0.0.0.0", 0), Handler
        )
        # server_close joins handlers after the MCP worker has stopped. No
        # background handler may mutate a receipt returned by solve().
        self._http.daemon_threads = False
        self._http_thread = threading.Thread(
            target=self._http.serve_forever, name="diana-mcp-endpoint", daemon=True
        )
        self._http_thread.start()

    def stage(self, public: Path):
        source = Path(__file__).with_name("assets") / "mcp_tools.ts"
        target = public / "diana-tools" / "mcp_tools.ts"
        target.parent.mkdir()
        payload = source.read_bytes()
        target.write_bytes(payload)
        self._receipt["client_extension_sha256"] = hashlib.sha256(payload).hexdigest()
        host = "127.0.0.1" if self.local else "host.containers.internal"
        return {
            "endpoint": f"http://{host}:{self._http.server_port}",
            "key": self.key,
            "extension_path": str(target)
            if self.local
            else "/input/diana-tools/mcp_tools.ts",
            "timeout_ms": max(1, int(self.config.get("call_timeout_s", 30) * 1000)),
        }

    def close(self):
        if self._closing:
            return
        self._closing = True
        if self._http_thread is not None and self._http_thread.is_alive():
            self._http.shutdown()
            self._http_thread.join(timeout=5)
        if (
            self._loop is not None
            and self._stop is not None
            and not self._loop.is_closed()
        ):
            if not self._ready.is_set() and self._task is not None:
                self._loop.call_soon_threadsafe(self._task.cancel)
            else:
                if self._lock.locked():
                    self._failure = self._failure or "tool_call_incomplete_at_shutdown"
                elif self._session is not None and not self._failure:

                    async def ping():
                        return await asyncio.wait_for(self._session.send_ping(), 2)

                    future = asyncio.run_coroutine_threadsafe(ping(), self._loop)
                    try:
                        future.result(timeout=2.2)
                    except Exception:
                        future.cancel()
                        self._failure = "mcp_health_check_failed"
                self._loop.call_soon_threadsafe(self._stop.set)
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=self.config.get("startup_timeout_s", 15) + 8)
            if self._worker.is_alive():
                self._failure = self._failure or "mcp_shutdown_failed"
        if self._http is not None:
            self._http.server_close()
        try:
            self._check_files()
        except (ValueError, OSError):
            self._failure = self._failure or "bound_input_changed"
        self._receipt["status"] = "failed" if self._failure else "closed"
        self._receipt["failure"] = self._failure

    def raise_if_failed(self, *, require_ready=False):
        if require_ready and not self._receipt["client_ready"]:
            self._failure = self._failure or "pi_tool_registration_missing"
        if self._failure:
            self._receipt.update(status="failed", failure=self._failure)
            raise ToolSessionError(
                "Pi tool session did not complete its declared contract", self.receipt()
            )


def _local_refs_only(value):
    if isinstance(value, dict):
        for key in ("$ref", "$dynamicRef"):
            if key in value and (
                not isinstance(value[key], str) or not value[key].startswith("#")
            ):
                raise ValueError("MCP input schemas require local references")
        for child in value.values():
            _local_refs_only(child)
    elif isinstance(value, list):
        for child in value:
            _local_refs_only(child)
