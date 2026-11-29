"""The isolated pi-coding container: host model proxy, socket routes, events trace."""

import http.client
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from alphadiana.harness._native.configuration import validate_config
from alphadiana.harness._native.deploy import bridge
from alphadiana.harness._native.isolation import ModelProxy, UnixForwarder


@pytest.fixture
def upstream():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers.get("Authorization"), body))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for chunk in (b"data: one\n\n", b"data: [DONE]\n\n"):
                self.wfile.write(chunk)
                self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(base=f"http://127.0.0.1:{server.server_port}/v1", seen=seen)
    server.shutdown()
    server.server_close()


def _post(port, path, token, body=b"{}"):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(
        "POST", path, body=body, headers={"Authorization": f"Bearer {token}"}
    )
    reply = connection.getresponse()
    return reply.status, reply.read()


def test_proxy_forwards_only_model_routes_with_the_host_key(upstream):
    proxy = ModelProxy(upstream.base, "sk-host-only-key", timeout=10).start()
    try:
        assert _post(proxy.port, "/v1/chat/completions", proxy.token) == (
            200,
            b"data: one\n\ndata: [DONE]\n\n",
        )
        assert _post(proxy.port, "/tokenize", proxy.token)[0] == 200
        assert _post(proxy.port, "/v1/responses", proxy.token)[0] == 200
        assert _post(proxy.port, "/v1/chat/completions", "guess")[0] == 401
        assert _post(proxy.port, "/v1/models", proxy.token)[0] == 404
        assert _post(proxy.port, "/admin", proxy.token)[0] == 404
    finally:
        proxy.close()
    assert [(path, auth) for path, auth, _ in upstream.seen] == [
        ("/v1/chat/completions", "Bearer sk-host-only-key"),
        ("/tokenize", "Bearer sk-host-only-key"),
        ("/v1/responses", "Bearer sk-host-only-key"),
    ]
    assert proxy.receipt() == {
        "requests": 3,
        "rejected": 3,
        "by_route": {"/v1/chat/completions": 1, "/tokenize": 1, "/v1/responses": 1},
        "upstream_errors": 0,
    }


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_bridge_routes_reach_the_host_sockets_without_the_model_key(
    tmp_path, monkeypatch, upstream, scheme
):
    proxy = ModelProxy(upstream.base, "sk-host-only-key", timeout=10).start()
    model_socket = UnixForwarder(tmp_path / "model.sock", proxy.port).start()
    tools_socket = UnixForwarder(tmp_path / "tools.sock", proxy.port).start()
    assert os.stat(tmp_path / "model.sock").st_mode & 0o777 == 0o666
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    seen = {}

    def native(command, **kwargs):
        home = tmp_path / "home" / ".pi" / "agent"
        seen["models"] = json.loads((home / "models.json").read_text())
        seen["env"] = kwargs["env"]
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    try:
        bridge.pi_run(
            {
                "problem": "fixture",
                "config": {
                    "model": "fixture",
                    "api_base": f"{scheme}://model.example/v1",
                    "api_key": proxy.token,
                    "context_window": 65536,
                    "max_tokens": 32000,
                },
                "tool_session": {
                    "endpoint": "http://127.0.0.1:1",
                    "key": "session-key",
                    "extension_path": "/input/diana-tools/mcp_tools.ts",
                },
                "isolation": {
                    "model_socket": str(tmp_path / "model.sock"),
                    "tool_socket": str(tmp_path / "tools.sock"),
                },
            }
        )
        provider = seen["models"]["providers"]["diana"]
        assert provider["apiKey"] == proxy.token
        assert "DIANA_MODEL_API_KEY" not in seen["env"]
        assert "sk-host-only-key" not in json.dumps(seen["env"])
        # Both container-local routes reach the host through their sockets.
        port = int(provider["baseUrl"].split(":")[2].split("/")[0])
        assert provider["baseUrl"] == f"http://127.0.0.1:{port}/v1"
        assert _post(port, "/v1/chat/completions", proxy.token)[0] == 200
        client = json.loads(seen["env"]["DIANA_MCP_TOOL_SESSION"])
        assert client["key"] == "session-key"
        assert _post(int(client["endpoint"].rsplit(":", 1)[1]), "/tokenize", proxy.token)[0] == 200
    finally:
        model_socket.close()
        tools_socket.close()
        proxy.close()
    assert not (tmp_path / "model.sock").exists()


def test_events_trace_keeps_the_committed_trajectory_of_a_stopped_run(tmp_path):
    def end(role, text, stop="stop", usage=None):
        message = {"role": role, "content": [{"type": "text", "text": text}]}
        if role == "assistant":
            message.update(stopReason=stop, usage=usage or {"input": 10, "output": 2})
        return json.dumps({"type": "message_end", "message": message})

    trace = tmp_path / "pi-events.jsonl"
    trace.write_text(
        "\n".join(
            [
                end("user", "task"),
                json.dumps({"type": "message_update", "message": {"role": "assistant"}}),
                end("assistant", "first"),
                end("assistant", "abandoned", stop="error"),
                end("assistant", "second", usage={"input": 30, "cacheRead": 5, "output": 4}),
                '{"type": "message_end", "message": {"role": "assist',  # cut by the stop
            ]
        )
    )
    projection = bridge.pi_trace_projection(trace)
    assert [step["content"] for step in projection["trajectory"]] == [
        "task",
        "first",
        "second",
    ]
    assert projection["token_usage"] == {"prompt_tokens": 55, "completion_tokens": 8}
    assert projection["messages"] == 4


@pytest.mark.parametrize(
    "change, message",
    [
        ({"network_isolation": "yes"}, "must be a boolean"),
        ({"network_isolation": True, "runtime": "process"}, "only to Pi task containers"),
        (
            {"network_isolation": True, "training": {"enabled": True}},
            "does not support native training",
        ),
    ],
)
def test_network_isolation_is_validated(change, message):
    config = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture",
        "api_base": "http://127.0.0.1:1/v1",
        **change,
    }
    with pytest.raises(ValueError, match=message):
        validate_config(config)


def test_a_pi_task_container_may_be_isolated():
    validate_config(
        {
            "image": "sha256:" + "a" * 64,
            "model": "fixture",
            "api_base": "http://127.0.0.1:1/v1",
            "network_isolation": True,
        }
    )


def test_a_unix_route_still_needs_the_proxy_token(tmp_path, upstream):
    proxy = ModelProxy(upstream.base, "sk-host-only-key", timeout=10).start()
    forwarder = UnixForwarder(tmp_path / "model.sock", proxy.port).start()
    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(tmp_path / "model.sock"))
        client.sendall(
            b"POST /v1/chat/completions HTTP/1.0\r\nContent-Length: 2\r\n"
            b"Authorization: Bearer wrong\r\n\r\n{}"
        )
        assert client.recv(64).startswith(b"HTTP/1.0 401")
        client.close()
    finally:
        forwarder.close()
        proxy.close()
    assert upstream.seen == []
