"""Host side of an isolated Pi task container: model proxy and unix-socket routes.

An isolated container runs with ``--network=none``. It reaches exactly two host
services through unix sockets in a mounted directory: a per-task model proxy and
the task's MCP tool session. The proxy holds the model credential and accepts
only a random per-task token, so the container never sees the real key and has
no route to any other host or the internet.
"""

from __future__ import annotations

import hmac
import http.client
import os
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

# Requests are model calls: generous for multimodal prompts, never unbounded.
MAX_REQUEST_BYTES = 64 * 1024 * 1024
_CHUNK = 64 * 1024


class ModelProxy:
    """Forward model generation (chat completions or the Responses API) and vLLM
    ``/tokenize`` with the host-held key."""

    def __init__(self, api_base: str, api_key: str | None, *, timeout: float | None):
        upstream = urlsplit(api_base)
        if upstream.scheme not in {"http", "https"} or not upstream.hostname:
            raise ValueError("model proxy requires an HTTP(S) api_base")
        self.token = secrets.token_urlsafe(32)
        self._upstream = upstream
        self._key = api_key or "keyless"
        self._timeout = timeout
        prefix = upstream.path.rstrip("/")
        self.routes = frozenset(
            {prefix + "/chat/completions", prefix + "/responses", "/tokenize"}
        )
        self._lock = threading.Lock()
        self._receipt = {"requests": 0, "rejected": 0, "by_route": {}, "upstream_errors": 0}
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _refuse(self, status):
                with owner._lock:
                    owner._receipt["rejected"] += 1
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                self._refuse(404)

            def do_POST(self):
                path = self.path.split("?", 1)[0]
                if not hmac.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + owner.token
                ):
                    return self._refuse(401)
                if path not in owner.routes:
                    return self._refuse(404)
                try:
                    size = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    return self._refuse(411)
                if not 0 <= size <= MAX_REQUEST_BYTES:
                    return self._refuse(413)
                body = self.rfile.read(size)
                with owner._lock:
                    owner._receipt["requests"] += 1
                    routes = owner._receipt["by_route"]
                    routes[path] = routes.get(path, 0) + 1
                owner._forward(self, path, body)

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._http.daemon_threads = True
        self._thread = threading.Thread(
            target=self._http.serve_forever, name="diana-model-proxy", daemon=True
        )

    @property
    def port(self) -> int:
        return self._http.server_port

    def start(self) -> "ModelProxy":
        self._thread.start()
        return self

    def receipt(self) -> dict:
        with self._lock:
            return {**self._receipt, "by_route": dict(self._receipt["by_route"])}

    def _forward(self, handler, path, body):
        connection_class = (
            http.client.HTTPSConnection
            if self._upstream.scheme == "https"
            else http.client.HTTPConnection
        )
        connection = connection_class(
            self._upstream.hostname, self._upstream.port, timeout=self._timeout
        )
        try:
            headers = {
                "Content-Type": handler.headers.get("Content-Type", "application/json"),
                "Accept": handler.headers.get("Accept", "*/*"),
                "Authorization": "Bearer " + self._key,
            }
            connection.request("POST", path, body=body, headers=headers)
            upstream = connection.getresponse()
            # HTTP/1.0 with Connection: close streams SSE without re-chunking.
            handler.send_response(upstream.status)
            for name in ("Content-Type", "Retry-After"):
                value = upstream.getheader(name)
                if value is not None:
                    handler.send_header(name, value)
            handler.send_header("Connection", "close")
            handler.end_headers()
            while True:
                data = upstream.read1(_CHUNK)
                if not data:
                    break
                handler.wfile.write(data)
                handler.wfile.flush()
        except (OSError, http.client.HTTPException):
            with self._lock:
                self._receipt["upstream_errors"] += 1
            try:
                handler.send_response(502)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            except OSError:
                pass
        finally:
            connection.close()
            handler.close_connection = True

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()


class UnixForwarder:
    """Expose one host loopback TCP port as a unix socket that a container can open."""

    def __init__(self, path: Path, port: int):
        self.path = Path(path)
        self._port = port
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.path))
        # The rootless container uid maps outside this user. The token or key
        # behind each route, not file ownership, authenticates the caller.
        os.chmod(self.path, 0o666)
        self._server.listen(64)
        self._closed = threading.Event()
        self._thread = threading.Thread(
            target=self._serve, name="diana-unix-forwarder", daemon=True
        )

    def start(self) -> "UnixForwarder":
        self._thread.start()
        return self

    def _serve(self):
        while not self._closed.is_set():
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(("127.0.0.1", self._port), timeout=10)
                upstream.settimeout(None)
            except OSError:
                client.close()
                continue
            pipe_both(client, upstream)

    def close(self) -> None:
        self._closed.set()
        try:
            self._server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._server.close()
        self.path.unlink(missing_ok=True)


def pipe_both(left: socket.socket, right: socket.socket) -> None:
    """Copy bytes both ways on daemon threads; each side closes after both finish."""
    remaining = [2]
    lock = threading.Lock()

    def copy(source, target):
        try:
            while True:
                data = source.recv(_CHUNK)
                if not data:
                    break
                target.sendall(data)
        except OSError:
            pass
        finally:
            try:
                target.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            with lock:
                remaining[0] -= 1
                done = remaining[0] == 0
            if done:
                left.close()
                right.close()

    for source, target in ((left, right), (right, left)):
        threading.Thread(target=copy, args=(source, target), daemon=True).start()
