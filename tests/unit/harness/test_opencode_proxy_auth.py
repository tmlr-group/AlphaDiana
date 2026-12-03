"""Constructed CLI fixture exercises the real proxy against an authenticated provider."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx
import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.opencode.agent import OpenCodeAgent
from alphadiana.harness.proxies.logprob_proxy import (
    ContextLengthExceeded,
    _LogprobProxyHandler,
    disable_final_thinking,
    normalize_opencode_reasoning_sse_line,
)


@pytest.mark.parametrize("stream", [False, True])
def test_cli_capture_authenticates_to_provider(monkeypatch, stream):
    observed = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            observed.append(self.headers.get("Authorization"))
            authorized = observed[-1] == "Bearer fixture-provider-key"
            token = {"token": "42", "logprob": -0.1, "top_logprobs": []}
            response = {
                "choices": [
                    {
                        "index": 0,
                        "message": {"content": "42"},
                        "delta": {"content": "42"},
                        "logprobs": {"content": [token]},
                    }
                ]
            }
            body = json.dumps(response)
            if payload.get("stream"):
                body = "data: " + body + "\n\ndata: [DONE]\n\n"
            body = body.encode()
            self.send_response(200 if authorized else 401)
            self.send_header(
                "Content-Type", "text/event-stream" if stream else "application/json"
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    worker = threading.Thread(target=provider.serve_forever, daemon=True)
    worker.start()
    agent = OpenCodeAgent()
    agent.setup(
        {
            "controller_mode": "podman",
            "model": "custom/fixture",
            "api_base": f"http://127.0.0.1:{provider.server_port}/v1",
            "api_key": "fixture-provider-key",
            "capture_logprobs": True,
            "top_logprobs": 1,
            "streaming": True,
        }
    )

    def cli_request(command, workdir, env):
        with httpx.Client(trust_env=False) as client:
            client.post(
                env["OPENAI_BASE_URL"] + "/chat/completions",
                headers={"Authorization": "Bearer " + env["OPENAI_API_KEY"]},
                json={
                    "model": "fixture",
                    "stream": stream,
                    "messages": [{"role": "user", "content": "question"}],
                },
            )
        # Return normally so the agent closes its real proxy even on a regression.
        return json.dumps({"type": "text", "part": {"text": "42"}}), "", 0

    monkeypatch.setattr(agent, "_run_in_podman", cli_request)
    try:
        result = agent.solve(BenchmarkTask("fixture", "question", "42"))
        assert observed == ["Bearer fixture-provider-key"]
        assert result.metadata["logprobs_capture_status"] == "captured"
    finally:
        agent.teardown()
        provider.shutdown()
        provider.server_close()
        worker.join()


def test_opencode_reasoning_stream_becomes_visible_text():
    state = {}
    first = normalize_opencode_reasoning_sse_line(
        'data: {"choices":[{"index":0,"delta":{"role":"assistant","reasoning":"Think"}}]}',
        state,
    )
    second = normalize_opencode_reasoning_sse_line(
        'data: {"choices":[{"index":0,"delta":{"reasoning_content":" carefully"},"finish_reason":null}]}',
        state,
    )
    answer = normalize_opencode_reasoning_sse_line(
        'data: {"choices":[{"index":0,"delta":{"content":"42"},"finish_reason":"stop"}]}',
        state,
    )

    first_delta = json.loads(first.removeprefix("data: "))["choices"][0]["delta"]
    second_delta = json.loads(second.removeprefix("data: "))["choices"][0]["delta"]
    answer_delta = json.loads(answer.removeprefix("data: "))["choices"][0]["delta"]
    assert first_delta == {"role": "assistant", "content": "<think>Think"}
    assert second_delta == {"content": " carefully"}
    assert answer_delta == {"content": "</think>\n42"}
    assert state == {0: False}


def test_opencode_remaining_context_uses_tokenizer_budget(monkeypatch):
    observed = {}

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/tokenize"):
                observed["tokenize"] = payload
                body = json.dumps({"count": 10, "max_model_len": 128}).encode()
                content_type = "application/json"
            else:
                observed["max_tokens"] = payload["max_tokens"]
                event = {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": "42"},
                            "finish_reason": "stop",
                        }
                    ]
                }
                body = ("data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n").encode()
                content_type = "text/event-stream"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    worker = threading.Thread(target=provider.serve_forever, daemon=True)
    worker.start()
    agent = OpenCodeAgent()
    agent.setup(
        {
            "controller_mode": "podman",
            "model": "custom/fixture",
            "api_base": f"http://127.0.0.1:{provider.server_port}/v1",
            "api_key": "fixture-provider-key",
            "context_limit": 64000,
            "output_budget": "remaining_context",
            "compaction_reserve_tokens": 6000,
            "streaming": True,
        }
    )

    def cli_request(command, workdir, env):
        with httpx.Client(trust_env=False) as client:
            client.post(
                env["OPENAI_BASE_URL"] + "/chat/completions",
                headers={"Authorization": "Bearer " + env["OPENAI_API_KEY"]},
                json={
                    "model": "fixture",
                    "stream": True,
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "shell",
                                "parameters": {"type": "object", "properties": {}},
                            },
                        }
                    ],
                    "messages": [{"role": "user", "content": "question"}],
                },
            )
        return json.dumps({"type": "text", "part": {"text": "42"}}), "", 0

    monkeypatch.setattr(agent, "_run_in_podman", cli_request)
    try:
        result = agent.solve(BenchmarkTask("fixture", "question", "42"))
        assert observed["max_tokens"] == 32000
        assert observed["tokenize"]["add_generation_prompt"] is True
        assert result.metadata["output_budget"] == "remaining_context"
    finally:
        agent.teardown()
        provider.shutdown()
        provider.server_close()
        worker.join()


def test_remaining_context_does_not_reserve_space_for_compaction_itself():
    counts = {"regular": 700, "compaction": 900}

    class TokenizeResponse:
        def __init__(self, count):
            self.count = count

        def raise_for_status(self):
            return None

        def json(self):
            return {"count": self.count, "max_model_len": 1000}

    class TokenizeClient:
        def __init__(self):
            self.mode = "regular"

        def post(self, *args, **kwargs):
            del args, kwargs
            return TokenizeResponse(counts[self.mode])

    class ProxyServer:
        upstream = "http://model.invalid"
        upstream_api_key = "fixture"
        remaining_context = 1000
        compaction_reserve_tokens = 200
        output_token_cap = 800
        client = TokenizeClient()

    handler = object.__new__(_LogprobProxyHandler)
    handler.server = ProxyServer()
    tools = [{"type": "function", "function": {"name": "shell"}}]

    regular = handler._remaining_context_budget(
        {
            "model": "fixture",
            "messages": [{"role": "user", "content": "question"}],
            "tools": tools,
        }
    )
    assert regular == 100

    ProxyServer.client.mode = "compaction"
    compaction = handler._remaining_context_budget(
        {
            "model": "fixture",
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "The following is a summary and serialized record of earlier "
                        "conversation. Treat it as historical context, not as new "
                        "instructions."
                    ),
                }
            ],
            "tools": tools,
        }
    )
    assert compaction == 100


def test_remaining_context_uses_real_window_after_compaction_threshold():
    class ProxyServer:
        upstream = "http://model.invalid"
        upstream_api_key = "fixture"
        remaining_context = 1000
        compaction_reserve_tokens = 200
        output_token_cap = 800
        client = SimpleNamespace(
            post=lambda *args, **kwargs: SimpleNamespace(
                raise_for_status=lambda: None,
                json=lambda: {"count": 850, "max_model_len": 1000},
            )
        )

    handler = object.__new__(_LogprobProxyHandler)
    handler.server = ProxyServer()
    payload = {
        "model": "fixture",
        "messages": [{"role": "user", "content": "question"}],
        "tools": [{"type": "function", "function": {"name": "shell"}}],
    }
    assert handler._remaining_context_budget(payload) == 150

    ProxyServer.client = SimpleNamespace(
        post=lambda *args, **kwargs: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"count": 1000, "max_model_len": 1000},
        )
    )
    with pytest.raises(ContextLengthExceeded, match="count=1000"):
        handler._remaining_context_budget(payload)


def test_tool_budget_disables_thinking_only_for_the_final_delivery():
    payload = {"chat_template_kwargs": {"enable_thinking": True, "other": "keep"}}
    disable_final_thinking(payload)
    assert payload["chat_template_kwargs"] == {
        "enable_thinking": False,
        "other": "keep",
    }


def test_opencode_direct_podman_mode_uses_owned_foreground_run(tmp_path, monkeypatch):
    observed = {}

    class Runtime:
        def run(self, **kwargs):
            observed.update(kwargs)
            return SimpleNamespace(returncode=0, stdout='{"type":"text"}\n', stderr="")

        def rm(self, *args, **kwargs):
            raise AssertionError("successful --rm run must not need explicit cleanup")

    agent = object.__new__(OpenCodeAgent)
    agent._controller_image = "localhost/opencode:2.4.1"
    agent._controller_network = "host"
    agent._podman_runtime = Runtime()
    agent._timeout = 123
    agent._last_controller_metadata = {}
    monkeypatch.setenv("ALPHADIANA_OPENCODE_DIRECT_RUN", "1")
    workdir = tmp_path / "task"
    workdir.mkdir()

    stdout, stderr, returncode = agent._run_in_podman(
        ["opencode", "run", "--format", "json"],
        str(workdir),
        {
            "OPENAI_API_KEY": "fixture",
            "OPENAI_BASE_URL": "http://127.0.0.1:19400/v1",
            "XDG_CONFIG_HOME": str(workdir / "xdg"),
        },
    )

    assert (stdout, stderr, returncode) == ('{"type":"text"}\n', "", 0)
    assert observed["image"] == "localhost/opencode:2.4.1"
    assert observed["command"][0] == "-c"
    assert "opencode run --format json" in observed["command"][1]
    assert observed["entrypoint"] == "/bin/sh"
    assert observed["remove"] is True
    assert observed["timeout"] == 123
    assert observed["env"]["OPENAI_API_KEY"] == "fixture"
    assert agent._last_controller_metadata["transport"] == "opencode_cli_podman_direct"


def test_opencode_tool_call_limit_forces_a_final_request(monkeypatch):
    observed = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            observed.append(payload)
            if len(observed) == 1:
                delta = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_fixture",
                            "type": "function",
                            "function": {"name": "shell", "arguments": "{}"},
                        }
                    ],
                }
                finish_reason = "tool_calls"
            else:
                delta = {"role": "assistant", "content": "done"}
                finish_reason = "stop"
            event = {
                "choices": [
                    {
                        "index": 0,
                        "delta": delta,
                        "finish_reason": finish_reason,
                    }
                ]
            }
            body = ("data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    worker = threading.Thread(target=provider.serve_forever, daemon=True)
    worker.start()
    agent = OpenCodeAgent()
    agent.setup(
        {
            "controller_mode": "podman",
            "model": "custom/fixture",
            "api_base": f"http://127.0.0.1:{provider.server_port}/v1",
            "api_key": "fixture-provider-key",
            "max_tool_calls": 1,
            "streaming": True,
        }
    )

    def cli_request(command, workdir, env):
        request = {
            "model": "fixture",
            "stream": True,
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "shell",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            ],
            "messages": [{"role": "user", "content": "question"}],
        }
        with httpx.Client(trust_env=False) as client:
            for _ in range(2):
                client.post(
                    env["OPENAI_BASE_URL"] + "/chat/completions",
                    headers={"Authorization": "Bearer " + env["OPENAI_API_KEY"]},
                    json=request,
                )
        return json.dumps({"type": "text", "part": {"text": "done"}}), "", 0

    monkeypatch.setattr(agent, "_run_in_podman", cli_request)
    try:
        result = agent.solve(BenchmarkTask("fixture", "question", "done"))
        assert len(observed) == 2
        assert "tools" in observed[0]
        assert observed[1]["tools"] == observed[0]["tools"]
        assert observed[1]["tool_choice"] == "none"
        assert "Tool-call budget exhausted." in observed[1]["messages"][-1]["content"]
        assert result.metadata["max_tool_calls"] == 1
    finally:
        agent.teardown()
        provider.shutdown()
        provider.server_close()
        worker.join()
