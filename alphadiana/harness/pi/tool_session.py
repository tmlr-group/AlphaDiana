"""One task's owned MCP process, explicit grants, bounded calls and Pi endpoint.

Scientific execution remains in the declared MCP provider. The official MCP SDK
owns stdio shutdown; this owner closes the endpoint, client and worker together.
"""

from __future__ import annotations

import asyncio
import copy
import hmac
import json
import math
import os
import secrets
import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


# Pi's built-in coding tools. A task session keeps them inactive unless the
# operator lists them, so MCP grants stay the complete tool surface by default.
PI_NATIVE_TOOLS = frozenset({"read", "bash", "edit", "write", "grep", "find", "ls"})


class _IntegerZero(Enum):
    """Retain zero's token sign without allocating per-number wrappers."""

    POSITIVE = "0"
    NEGATIVE = "-0"


def _same_json_value(left, right, *, numeric_equivalence=False):
    """Compare actual JSON values, including types, without key-order dependence."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float, Decimal)) and isinstance(
        right, (int, float, Decimal)
    ):
        if numeric_equivalence:
            return left == right
        if type(left) is not type(right):
            return False
        if left == right == 0:
            return math.copysign(1, left) == math.copysign(1, right)
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _same_json_value(
                left[key], right[key], numeric_equivalence=numeric_equivalence
            )
            for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _same_json_value(a, b, numeric_equivalence=numeric_equivalence)
            for a, b in zip(left, right)
        )
    return left == right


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
        "native_tools",
        "image_history_messages",
        "receipt_results",
        "continue_nudges",
        "allow_candidate_extensions",
    }:
        raise ValueError("invalid Pi tool_session settings")
    if type(config.get("allow_candidate_extensions", False)) is not bool:
        raise ValueError("tool_session.allow_candidate_extensions must be a boolean")
    native = config.get("native_tools", [])
    if (
        not isinstance(native, list)
        or len(set(native)) != len(native)
        or not set(native) <= PI_NATIVE_TOOLS
    ):
        raise ValueError(
            f"native_tools must be unique Pi built-in tools from {sorted(PI_NATIVE_TOOLS)}"
        )
    history = config.get("image_history_messages")
    if history is not None and (type(history) is not int or history < 1):
        raise ValueError("image_history_messages must be a positive integer")
    if config.get("receipt_results", "full") not in {"full", "digest"}:
        raise ValueError("receipt_results must be 'full' or 'digest'")
    nudges = config.get("continue_nudges", 0)
    if type(nudges) is not int or not 0 <= nudges <= 20:
        raise ValueError("continue_nudges must be an integer from 0 to 20")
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
    if set(ids) & set(native):
        raise ValueError("MCP tool_ids cannot reuse Pi built-in tool names")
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
        raise ValueError("tool_session files must be explicit JSON value bindings")
    for ref in files:
        if (
            not isinstance(ref, dict)
            or set(ref) != {"path", "expected_path"}
            or any(
                not isinstance(ref[key], str) or not Path(ref[key]).is_absolute()
                for key in ("path", "expected_path")
            )
        ):
            raise ValueError(
                "tool_session files require absolute path and expected_path; replace sha256 with an independent expected JSON file"
            )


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
        self,
        config,
        *,
        task_id,
        tool_ids,
        local=True,
        remaining_timeout=None,
        isolated=False,
        endpoint=True,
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
        # An isolated container reaches this endpoint only through a host unix
        # socket route, so it never listens beyond the host loopback.
        self.isolated = isolated
        # In-process clients call the owner directly and need no HTTP endpoint.
        self.endpoint = endpoint
        self.session_id = uuid.uuid4().hex
        self.key = secrets.token_urlsafe(32)
        self.deadline = (
            None
            if remaining_timeout is None
            else time.monotonic() + max(0, remaining_timeout)
        )
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._cancelled = threading.Event()
        self._task = None
        self._loop = self._stop = self._session = None
        self._worker = self._http_thread = self._http = None
        self._failure = None
        self._catalog = []
        self._validators = {}
        self._replies = {}
        self._bound_values = None
        self._bound_bytes = {}
        self._closing = False
        self._attempts = 0
        self._receipt = {
            "schema": "alphadiana.mcp-tool-session.v2",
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
        }

    @property
    def credentials(self):
        from alphadiana.results.store import _looks_sensitive_key

        return (self.key,) + tuple(
            v
            for k, v in self.config["server"].get("env", {}).items()
            if _looks_sensitive_key(k, environment=True)
        )

    def _sanitize(self, value, *, sensitive_fields=True):
        from alphadiana.harness._native.evidence import redact_payload

        return redact_payload(
            value, credentials=self.credentials, sensitive_fields=sensitive_fields
        )

    def _remaining(self, maximum):
        return (
            maximum
            if self.deadline is None
            else max(0, min(maximum, self.deadline - time.monotonic()))
        )

    def _check_files(self):
        from alphacore.storage import read_bytes

        def parse(payload):
            def integer(value):
                # Python int erases -0. Singleton tokens also keep integer zero
                # distinct from the exact fractional Decimal representation.
                return _IntegerZero(value) if value in ("0", "-0") else int(value)

            def reject_constant(value):
                raise ValueError("MCP configuration requires finite JSON numbers")

            def unique_object(pairs):
                value = {}
                for key, child in pairs:
                    if key in value:
                        raise ValueError(
                            "MCP configuration requires unique object keys"
                        )
                    value[key] = child
                return value

            return json.loads(
                payload,
                parse_int=integer,
                parse_float=Decimal,
                parse_constant=reject_constant,
                object_pairs_hook=unique_object,
            )

        try:
            if self._bound_values is None:
                bindings = []
                for ref in self.config.get("files", []):
                    path, expected_path = Path(ref["path"]), Path(ref["expected_path"])
                    if path.samefile(expected_path):
                        raise ValueError(
                            "MCP expected input must be an independent file"
                        )
                    expected = parse(
                        read_bytes(
                            expected_path.parent,
                            expected_path.name,
                            limit=32 * 1024 * 1024,
                        )
                    )
                    bindings.append((path, expected))
                self._bound_values = bindings
            for index, (path, expected) in enumerate(self._bound_values):
                payload = read_bytes(path.parent, path.name, limit=32 * 1024 * 1024)
                if self._bound_bytes.get(index) == payload:
                    continue
                if not _same_json_value(parse(payload), expected):
                    raise ValueError("MCP bound configuration changed")
                self._bound_bytes[index] = payload
        except (ValueError, OSError, RecursionError, InvalidOperation):
            self._failure = self._failure or "bound_input_changed"
            raise ValueError(
                "MCP bound configuration changed or is unreadable"
            ) from None

    def __enter__(self):
        try:
            if self._cancelled.is_set():
                raise RuntimeError("MCP session was cancelled before startup")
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
            if self.endpoint:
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
        from jsonschema import Draft202012Validator
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._loop = asyncio.get_running_loop()
        self._task = asyncio.current_task()
        self._stop = asyncio.Event()
        if self._cancelled.is_set():
            raise asyncio.CancelledError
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
                        if len(
                            json.dumps(self._catalog, allow_nan=False).encode()
                        ) > self.config.get("max_result_bytes", 1048576):
                            raise ValueError("MCP catalog exceeds result budget")
                        self._receipt["server_info"] = self._sanitize(
                            info.serverInfo.model_dump(mode="json")
                        )
                        self._receipt["catalog"] = copy.deepcopy(self._catalog)
                        self._receipt["catalog_redacted"] = (
                            self._sanitize(self._catalog) != self._catalog
                        )

                    await asyncio.wait_for(
                        initialize(),
                        self._remaining(self.config.get("startup_timeout_s", 15)),
                    )
                    self._ready.set()
                    await self._stop.wait()

    def receipt(self):
        return self._sanitize(copy.deepcopy(self._receipt))

    def catalog(self):
        """The granted provider definitions, as a client must expose them."""
        return copy.deepcopy(self._catalog)

    def _register(self, tool_ids, tools, *, failure):
        with self._lock:
            if tool_ids != list(self.tool_ids) or not _same_json_value(
                tools, self._catalog, numeric_equivalence=True
            ):
                self._failure = self._failure or failure
                return False
            self._receipt["client_ready"] = True
            return True

    def register_client(self, tool_ids, tools, *, client):
        """Record an in-process client's model-visible tool definitions.

        Like Pi's ``/ready`` registration, the definitions the client reports are
        compared with the provider catalog and a mismatch fails the session. The
        report comes from Diana's own harness code (not from the model), so this
        attests that harness-built specs match the catalog. ``client`` names the
        harness for the receipt.
        """
        if not isinstance(client, str) or not client.strip():
            raise ValueError("register_client requires a client identity")
        if not self._register(
            tool_ids, tools, failure="client_tool_registration_mismatch"
        ):
            raise ToolSessionError(
                "client tool registration does not match the provider catalog",
                self.receipt(),
            )
        with self._lock:
            self._receipt["client"] = client

    def _reply(self, *, result=None, error=None):
        return {
            "result": result,
            "error": error,
            "remaining_calls": max(
                0, self.config.get("max_calls", 50) - self._attempts
            ),
        }

    def record_nudge(self, request):
        """Record one continue nudge Pi sent after a turn without a tool call."""
        limit = self.config.get("continue_nudges", 0)
        with self._lock:
            nudges = self._receipt.setdefault("continue_nudges", [])
            if (
                set(request) != {"consecutive", "after_calls"}
                or type(request["consecutive"]) is not int
                or not 1 <= request["consecutive"] <= limit
                or type(request["after_calls"]) is not int
                or request["after_calls"] < 0
                or len(nudges) >= self.config.get("max_calls", 50)
            ):
                return 400, {"error": "invalid_nudge"}
            nudges.append(
                {
                    "index": len(nudges) + 1,
                    "consecutive": request["consecutive"],
                    "after_calls": request["after_calls"],
                    "actual_calls": self._receipt["actual_calls"],
                    "at": time.time(),
                }
            )
            return 200, {"ok": True}

    def call(self, call_id, name, arguments):
        with self._lock:
            if self._closing or self._failure or self._cancelled.is_set():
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
                    # Match the JSON tree actually forwarded over MCP, including
                    # Python tuple/list normalization, without retaining aliases.
                    arguments = json.loads(encoded_arguments)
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
                if len(encoded_arguments) > self.config.get(
                    "max_request_bytes", 1048576
                ):
                    entry.update(status="rejected", reason="request_exceeds_budget")
                    return self._reply(error="request_exceeds_budget")
                replay = self._replies.get(call_id)
                if replay is not None:
                    previous, reply = replay
                    if not _same_json_value([name, arguments], previous):
                        entry.update(status="rejected", reason="call_identity_changed")
                        return self._reply(error="call_identity_changed")
                else:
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
                    entry.update(status="rejected", reason="invalid_or_changed_input")
                    return self._reply(error="invalid_or_changed_input")
                if replay is not None:
                    self._receipt["replayed_calls"] += 1
                    entry.update(status="replayed")
                    return self._reply(result=copy.deepcopy(reply))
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
                        native_result_bytes=len(payload),
                    )
                    return self._reply(error="tool_result_exceeds_budget")
                # Forward scientific payloads unchanged except exact known
                # credentials. Persistence policy applies to the receipt only.
                result = self._sanitize(native, sensitive_fields=False)
                failed = result.get("isError", False)
                self._receipt["failed_calls" if failed else "successful_calls"] += 1
                entry["status"] = "tool_error" if failed else "completed"
                if self.config.get("receipt_results", "full") == "digest":
                    # Image observations make full receipts unbounded across a
                    # long episode; the digest still binds what the model saw.
                    import hashlib

                    entry.update(
                        result_sha256=hashlib.sha256(payload).hexdigest(),
                        result_bytes=len(payload),
                    )
                else:
                    entry.update(
                        result=self._sanitize(result),
                        result_redacted=self._sanitize(result) != result,
                    )
                self._replies[call_id] = (
                    [name, arguments],
                    copy.deepcopy(result),
                )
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
                    },
                )

            def do_POST(self):
                if not self.authorized():
                    return self.reply(401, {"error": "unauthorized"})
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    limit = owner.config.get("max_request_bytes", 1048576)
                    if self.path == "/ready" and size >= 0:
                        owner._receipt["registration_request_bytes"] = size
                    if not 0 <= size <= limit:
                        if self.path == "/ready" and size > limit:
                            owner._failure = "registration_exceeds_request_budget"
                        raise ValueError()
                    payload = self.rfile.read(size)
                    # Pi acknowledges effective IEEE-754 schema numbers. Parse
                    # its shortest decimal spelling back to that same value.
                    request = (
                        json.loads(payload, parse_int=float, parse_float=float)
                        if self.path == "/ready"
                        else json.loads(payload)
                    )
                    if not isinstance(request, dict):
                        raise ValueError()
                except (ValueError, TimeoutError):
                    return self.reply(400, {"error": "invalid_request"})
                if self.path == "/ready":
                    if set(request) != {"tool_ids", "tools"} or not owner._register(
                        request.get("tool_ids"),
                        request.get("tools"),
                        failure="pi_tool_registration_mismatch",
                    ):
                        owner._failure = "pi_tool_registration_mismatch"
                        return self.reply(400, {"error": "tool_registration_mismatch"})
                    return self.reply(200, {"ok": True})
                if self.path == "/nudge":
                    return self.reply(*owner.record_nudge(request))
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
            ("127.0.0.1" if self.local or self.isolated else "0.0.0.0", 0), Handler
        )
        # server_close joins handlers after the MCP worker has stopped. No
        # background handler may mutate a receipt returned by solve().
        self._http.daemon_threads = False
        self._http_thread = threading.Thread(
            target=self._http.serve_forever, name="diana-mcp-endpoint", daemon=True
        )
        self._http_thread.start()

    def stage(self, public: Path):
        if self._http is None:
            raise RuntimeError(
                "this tool session has no HTTP endpoint (endpoint=False); "
                "in-process clients call the session directly"
            )
        source = Path(__file__).with_name("assets") / "mcp_tools.ts"
        target = public / "diana-tools" / "mcp_tools.ts"
        target.parent.mkdir()
        payload = source.read_bytes()
        target.write_bytes(payload)
        host = (
            "127.0.0.1" if self.local or self.isolated else "host.containers.internal"
        )
        return {
            "endpoint": f"http://{host}:{self._http.server_port}",
            "key": self.key,
            "extension_path": str(target)
            if self.local
            else "/input/diana-tools/mcp_tools.ts",
            "timeout_ms": max(1, int(self.config.get("call_timeout_s", 30) * 1000)),
            "native_tools": list(self.config.get("native_tools", [])),
            "disable_builtin_tools": self.config.get(
                "allow_candidate_extensions", False
            ),
            "image_history_messages": self.config.get("image_history_messages"),
            "continue_nudges": self.config.get("continue_nudges", 0),
        }

    def cancel(self):
        """Request shutdown without racing the owning context manager's close."""
        self._cancelled.set()
        loop, task = self._loop, self._task
        if loop is not None and task is not None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                if not loop.is_closed():
                    raise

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
            pass  # _check_files records the failure without retaining input data.
        self._receipt["status"] = "failed" if self._failure else "closed"
        self._receipt["failure"] = self._failure
        self._replies.clear()
        self._bound_values = None
        self._bound_bytes.clear()

    def bind_candidate_tool_calls(self, trajectory, *, image_composition):
        """Verify the image policy receipt and reconcile candidate-mode tool calls."""
        if image_composition is not True:
            self._failure = self._failure or "candidate_mcp_image_policy_missing"
            return
        recorded = {
            (call["id"], call["tool"])
            for message in trajectory
            if message.get("role") == "assistant"
            for call in message.get("tool_calls", [])
        }
        successes = {
            message["tool_use_id"]
            for message in trajectory
            if message.get("role") == "tool_result" and not message.get("is_error")
        }
        forwarded = {
            (entry["call_id"], entry["name"])
            for entry in self._receipt["calls"]
            if entry["actual_invoked"]
        }
        if not forwarded <= recorded or not successes <= {
            call_id for call_id, _ in forwarded
        }:
            self._failure = self._failure or "candidate_tool_trace_mismatch"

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
