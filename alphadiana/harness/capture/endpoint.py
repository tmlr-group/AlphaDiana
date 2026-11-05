"""Owned bounded HTTP/SSE transport for a native capture episode."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import copy
import json
import math
import secrets
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Mapping

try:
    import httpx
except ImportError:  # pragma: no cover - exercised by a minimal core install
    httpx = None  # type: ignore[assignment]

from alphadiana.harness.capture.records import (
    MAX_CAPTURE_BYTES,
    MAX_MESSAGE_BYTES,
    _json_bytes,
)

from alphadiana.harness.capture.producer import (
    NativeCapture,
)


def _completion_url(base: str) -> str:
    value = str(base or "").strip().rstrip("/")
    if value.endswith("/v1"):
        return value + "/chat/completions"
    return value + "/v1/chat/completions"


def _aggregate_sse(raw: bytes) -> dict[str, Any]:
    """Aggregate a standard streamed response without decoding generated text."""

    aggregate: dict[str, Any] = {"choices": [], "usage": None}
    states: dict[int, dict[str, Any]] = {}
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            item = json.loads(data)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, Mapping):
            continue
        for key in ("id", "object", "created", "model"):
            if key in item:
                aggregate[key] = item[key]
        if isinstance(item.get("usage"), Mapping):
            aggregate["usage"] = dict(item["usage"])
        for fallback, raw_choice in enumerate(item.get("choices") or []):
            if not isinstance(raw_choice, Mapping):
                continue
            index = raw_choice.get("index", fallback)
            if type(index) is not int or index < 0:
                index = fallback
            state = states.setdefault(
                index,
                {
                    "role": "assistant",
                    "content": [],
                    "tool_calls": {},
                    "finish_reason": None,
                },
            )
            delta = raw_choice.get("delta")
            if not isinstance(delta, Mapping):
                delta = (
                    raw_choice.get("message")
                    if isinstance(raw_choice.get("message"), Mapping)
                    else {}
                )
            if delta.get("role"):
                state["role"] = delta["role"]
            if delta.get("content") not in (None, ""):
                state["content"].append(str(delta["content"]))
            for call_fallback, call in enumerate(delta.get("tool_calls") or []):
                if not isinstance(call, Mapping):
                    continue
                call_index = call.get("index", call_fallback)
                current = state["tool_calls"].setdefault(call_index, {})
                if call.get("id"):
                    current["id"] = call["id"]
                if call.get("type"):
                    current["type"] = call["type"]
                if isinstance(call.get("function"), Mapping):
                    function = current.setdefault("function", {})
                    for key in ("name", "arguments"):
                        if call["function"].get(key):
                            function[key] = str(function.get(key, "")) + str(call["function"][key])
            if raw_choice.get("finish_reason"):
                state["finish_reason"] = raw_choice["finish_reason"]
    choices = []
    for index in sorted(states):
        state = states[index]
        message: dict[str, Any] = {
            "role": state["role"],
            "content": "".join(state["content"]),
        }
        calls = []
        for call_index in sorted(state["tool_calls"]):
            call = dict(state["tool_calls"][call_index])
            calls.append(call)
        if calls:
            message["tool_calls"] = calls
        choices.append(
            {
                "index": index,
                "message": message,
                "finish_reason": state["finish_reason"],
            }
        )
    aggregate["choices"] = choices
    return aggregate


def completion_sse(response: Mapping[str, Any]) -> bytes:
    """Project one captured JSON completion to the stream Pi expects."""

    choice = response["choices"][0]
    message = choice["message"]
    delta = {key: message[key] for key in ("role", "content", "tool_calls") if key in message}
    if delta.get("tool_calls"):
        delta["tool_calls"] = [
            dict(tool, index=index) for index, tool in enumerate(delta["tool_calls"])
        ]
    base = {key: response.get(key, "") for key in ("id", "created", "model")}
    base["object"] = "chat.completion.chunk"
    chunks = [
        {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
        {
            **base,
            "choices": [{"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}],
        },
        {**base, "choices": [], "usage": response.get("usage")},
    ]
    return (
        "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n"
    ).encode()


@dataclass(frozen=True, slots=True)
class Backend:
    """Credentials retained by the host-side capture proxy only."""

    url: str
    key: str = ""


class TokenCaptureEndpoint:
    """Bounded, bearer-protected proxy for one isolated native episode."""

    def __init__(
        self,
        backend: Backend | Mapping[str, Any] | Any,
        capture: NativeCapture,
        timeout: float,
        *,
        complete: Callable[[dict[str, Any]], Mapping[str, Any]] | None = None,
        bind_host: str = "127.0.0.1",
        advertise_host: str = "",
        max_bytes: int = MAX_MESSAGE_BYTES,
    ) -> None:
        if isinstance(backend, Backend):
            resolved_backend = backend
        elif isinstance(backend, Mapping):
            resolved_backend = Backend(str(backend.get("url", "")), str(backend.get("key", "")))
        else:
            resolved_backend = Backend(
                str(getattr(backend, "url", "")), str(getattr(backend, "key", ""))
            )
        if not resolved_backend.url.strip():
            raise ValueError("capture backend URL is required")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("capture timeout must be positive and finite")
        if type(max_bytes) is not int or max_bytes < 1024:
            raise ValueError("max_bytes must be a positive bound")
        if httpx is None:
            raise RuntimeError(
                "Native training capture requires the AlphaDiana 'agents' extra (httpx)"
            )
        self.key = secrets.token_hex(32)
        self.backend = resolved_backend
        self.capture = capture
        self.timeout = float(timeout)
        self.complete = complete
        self.max_bytes = max_bytes
        self.lock = threading.Lock()
        self.bind_host = str(bind_host or "127.0.0.1")
        self.advertise_host = str(advertise_host or "")
        self.client = httpx.Client(trust_env=False, timeout=self.timeout)
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(owner.timeout)

            def log_message(self, *args: object) -> None:
                pass

            def _authorized(self) -> bool:
                if self.headers.get("Authorization") == "Bearer " + owner.key:
                    return True
                self.send_error(403, "Forbidden")
                return False

            def _read_json(self) -> dict[str, Any]:
                raw_length = self.headers.get("Content-Length", "")
                try:
                    length = int(raw_length)
                except ValueError as exc:
                    raise ValueError("invalid request length") from exc
                if not 0 < length <= owner.max_bytes:
                    raise ValueError("request size exceeds capture bound")
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError("truncated capture request")
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError("capture request must be an object")
                return value

            def _reply(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def _backend_request(self, payload: dict[str, Any]) -> dict[str, Any]:
                if owner.complete is not None:
                    response = owner.complete(payload)
                    encoded = _json_bytes(response)
                    if len(encoded) > owner.max_bytes:
                        raise ValueError("completion size exceeds capture bound")
                    if not isinstance(response, Mapping):
                        raise ValueError("completion callback returned a non-object")
                    return dict(response)
                headers = (
                    {"Authorization": "Bearer " + owner.backend.key} if owner.backend.key else {}
                )
                content = bytearray()
                with owner.client.stream(
                    "POST",
                    _completion_url(owner.backend.url),
                    json=payload,
                    headers=headers,
                ) as upstream:
                    upstream.raise_for_status()
                    for chunk in upstream.iter_bytes():
                        content.extend(chunk)
                        if len(content) > owner.max_bytes:
                            raise ValueError("completion size exceeds capture bound")
                    content_type = upstream.headers.get("content-type", "")
                if "text/event-stream" in content_type:
                    return _aggregate_sse(bytes(content))
                response = json.loads(content)
                if not isinstance(response, dict):
                    raise ValueError("backend completion must be an object")
                return response

            def do_POST(self) -> None:
                if not self._authorized():
                    return
                if self.path not in {"/v1/chat/completions", "/chat/completions"}:
                    self.send_error(404, "Not found")
                    return
                with owner.lock:
                    try:
                        request = self._read_json()
                        if owner.capture.failed:
                            raise ValueError("native capture has failed")
                        previous = owner.capture.calls[-1] if owner.capture.calls else None
                        if previous is not None and _json_bytes(request) == _json_bytes(
                            previous.get("harness_request")
                        ):
                            # A provider delivery retry is not a new policy sample.
                            # Replay only the last exact request in this episode;
                            # NativeCapture still validates every new transition.
                            response = previous["response"]
                        else:
                            payload = owner.capture.prepare(request)
                            response = self._backend_request(payload)
                            owner.capture.record(payload, response)
                            request_bytes = len(_json_bytes(request))
                            if owner.capture._captured_bytes + request_bytes > MAX_CAPTURE_BYTES:
                                raise ValueError("native capture exceeds its byte budget")
                            owner.capture._captured_bytes += request_bytes
                            owner.capture.calls[-1]["harness_request"] = copy.deepcopy(request)
                        body = (
                            completion_sse(response)
                            if request.get("stream")
                            else _json_bytes(response)
                        )
                        if len(body) > owner.max_bytes:
                            raise ValueError("completion projection exceeds capture bound")
                        try:
                            self._reply(
                                200,
                                body,
                                "text/event-stream" if request.get("stream") else "application/json",
                            )
                        except (BrokenPipeError, ConnectionResetError, TimeoutError):
                            # Evidence is already validated and recorded. A lost
                            # client must retry identically or fail validation.
                            return
                    except Exception:
                        owner.capture.failed = True
                        try:
                            self.send_error(
                                502,
                                "native training capture failed; retry is not trainable",
                            )
                        except OSError:
                            pass

            def do_GET(self) -> None:
                if not self._authorized():
                    return
                if self.path not in {"/v1/models", "/models"}:
                    self.send_error(404, "Not found")
                    return
                # Pi normally does not query models because models.json is
                # pinned, but this response keeps the provider bridge portable.
                body = _json_bytes(
                    {
                        "object": "list",
                        "data": [{"id": owner.capture.model_name, "object": "model"}],
                    }
                )
                self._reply(200, body, "application/json")

        self.server = ThreadingHTTPServer((self.bind_host, 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "TokenCaptureEndpoint":
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def start(self) -> None:
        if getattr(self, "server", None) is None:
            raise RuntimeError("capture endpoint is closed")
        if not self.thread.is_alive():
            self.thread.start()

    def close(self) -> None:
        server = getattr(self, "server", None)
        if server is None:
            return
        self.server = None
        if self.thread.is_alive():
            server.shutdown()
        server.server_close()
        self.thread.join(timeout=5)
        self.client.close()

    stop = close

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    @property
    def url(self) -> str:
        server = getattr(self, "server", None)
        if server is None:
            raise RuntimeError("capture endpoint is closed")
        port = server.server_address[1]
        host = self.advertise_host or server.server_address[0]
        if host in {"", "0.0.0.0", "::"}:
            host = "127.0.0.1"
        return f"http://{host}:{port}"

    @property
    def base_url(self) -> str:
        return self.url + "/v1"

# Retain historical trusted pickle and reflection paths through the compatibility alias.
_completion_url.__module__ = 'alphadiana.harness._internal.capture_endpoint'
_aggregate_sse.__module__ = 'alphadiana.harness._internal.capture_endpoint'
completion_sse.__module__ = 'alphadiana.harness._internal.capture_endpoint'
Backend.__module__ = 'alphadiana.harness._internal.capture_endpoint'
TokenCaptureEndpoint.__module__ = 'alphadiana.harness._internal.capture_endpoint'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.capture_endpoint'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'capture_endpoint', _sys.modules[__name__])
