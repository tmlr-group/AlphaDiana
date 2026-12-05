"""Offline tokenizer faults at Diana's packaged Pi runtime boundary."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import as_file, files
from pathlib import Path

import pytest

from alphadiana.harness._native.deploy import bridge


def test_packaged_tokenizer_policy():
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not node:
        pytest.skip("Set ALPHAHEBE_TEST_NODE to the approved Node runtime")
    resource = files("alphadiana.harness._native.deploy").joinpath("pi_runtime.mjs")
    with as_file(resource) as runtime:
        result = subprocess.run(
            [node, str(Path(__file__).with_suffix(".mjs")), str(runtime)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "statuses, generation_status, expected_requests",
    [
        ((502, 200, 200), 200, ["tokenize", "tokenize", "tokenize", "generate"]),
        (
            (502, 429, 200, 200),
            200,
            ["tokenize", "tokenize", "tokenize", "tokenize", "generate"],
        ),
        ((401,), 200, ["tokenize"]),
        ((400,), 200, ["tokenize"]),
        ((503, 503, 503), 200, ["tokenize", "tokenize", "tokenize"]),
        ((502, 200, 200), 502, ["tokenize", "tokenize", "tokenize", "generate"]),
        ((200, 401), 200, ["tokenize", "tokenize"]),
    ],
)
def test_pinned_pi_never_generates_until_tokenizer_succeeds(
    tmp_path, monkeypatch, statuses, generation_status, expected_requests
):
    sdk = os.environ.get("ALPHAHEBE_TEST_PI_SDK")
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not sdk or not node:
        pytest.skip("Set the approved Pi 1.5.0 SDK and Node paths")
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(Path(node).parent) + os.pathsep + os.environ["PATH"])
    requests = []
    tokenize_statuses = iter(statuses)
    prompt_tokens = 90_000  # Synthetic count returned by the gateway fixture.

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/tokenize":
                requests.append("tokenize")
                status = next(tokenize_statuses, 400)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "0")
                self.end_headers()
                result = (
                    {"count": prompt_tokens, "max_model_len": 131072}
                    if status == 200
                    else {}
                )
                self.wfile.write(json.dumps(result).encode())
                return
            requests.append("generate")
            assert (
                body.get("max_tokens", body.get("max_completion_tokens"))
                == 131072 - prompt_tokens
            )
            if generation_status != 200:
                self.send_response(generation_status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"fixture model outage"}}')
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for info in [
                {
                    "delta": {"role": "assistant", "content": "ok"},
                    "finish_reason": None,
                },
                {"delta": {}, "finish_reason": "stop"},
            ]:
                chunk = {
                    "id": "fixture",
                    "model": "fixture",
                    "choices": [{"index": 0, **info}],
                }
                self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = {
            "problem": "Reply with ok, without tools.",
            "work_dir": str(tmp_path),
            "config": {
                "model": "fixture",
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "pi_bin": str(Path(sdk) / "dist/cli.js"),
                "timeout": 15,
                "context_window": 131072,
                "reasoning": "medium",
                "runtime_settings": {
                    "context_window": 131072,
                    "output_budget": "remaining_context",
                    "reasoning": "medium",
                    "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
                    "compaction": {
                        "enabled": True,
                        "reserve_tokens": 16384,
                        "keep_recent_tokens": 20000,
                    },
                    "transient_retries": 0,
                },
            },
        }
        if generation_status != 200:
            with pytest.raises(RuntimeError, match="model request did not complete"):
                bridge.pi_run(request)
            assert bridge.PHASE == "execution"
        elif statuses[-1] == 200:
            result = bridge.pi_run(request)
            assert result["answer"] == "ok"
            assert result["response_json"]["runtime_budgets"][0][
                "tokenize_attempts"
            ] == len(statuses)
        else:
            with pytest.raises(
                RuntimeError, match="tokenizer preparation failed; no partial answer"
            ):
                bridge.pi_run(request)
            assert bridge.PHASE == "tokenize"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    assert requests == expected_requests
