"""Actual OpenCode CLI against synthetic HTTP; no model or container required."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.opencode.agent import OpenCodeAgent


@pytest.mark.parametrize(
    "answer", ["23", "```python\nfor i in range(2):\n    print(i)\n```"]
)
@pytest.mark.parametrize("markdown_source", ["inline", "path"])
def test_native_opencode_transmits_controls_and_isolates_host_state(
    tmp_path, monkeypatch, markdown_source, answer
):
    binary = os.environ.get("ALPHADIANA_TEST_OPENCODE_BIN")
    if not binary:
        pytest.skip("Set ALPHADIANA_TEST_OPENCODE_BIN to pinned native OpenCode 1.3.2")
    requests = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, finish in [
                ({"role": "assistant", "content": answer}, None),
                ({}, "stop"),
            ]:
                event = {
                    "id": "synthetic-request-contract",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": body["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                }
                if finish:
                    event["usage"] = {
                        "prompt_tokens": 9,
                        "completion_tokens": 2,
                        "total_tokens": 11,
                        "prompt_tokens_details": {"cached_tokens": 3},
                        "completion_tokens_details": {"reasoning_tokens": 1},
                    }
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    agent = OpenCodeAgent()
    observed = []
    original_popen = subprocess.Popen

    def launch(command, **kwargs):
        observed.append(kwargs)
        return original_popen(command, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "ambient-data"))
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"model":"ambient/wrong-model"}')
    monkeypatch.setenv("OPENCODE_CONFIG", str(tmp_path / "missing-config.json"))
    settings = {
        "controller_mode": "host",
        "opencode_bin": binary,
        "model": "custom/request-contract-model",
        "model_name": "request-contract-model",
        "api_base": f"http://127.0.0.1:{server.server_port}/v1",
        "api_key": "synthetic",
        "timeout": 30,
        "temperature": 0.2,
        "top_p": 0.9,
        "top_k": 20,
        "max_tokens": 128,
        "context_limit": 8192,
        "output_limit": 256,
        "enable_thinking": False,
        "streaming": True,
        "tool_call": False,
        "agent_md_content": '---\nmode: primary\ndescription: Native contract candidate\nhidden: false\ndisable: false\ncolor: accent\nsteps: 1\npermission:\n  "*": deny\n---\nCandidate identity: native-contract-marker. Return the answer.',
        "system_prompt": "Only return the number.",
    }
    if markdown_source == "path":
        markdown_path = tmp_path / "bounded-agent.md"
        markdown_path.write_text(settings.pop("agent_md_content"))
        settings["agent_md_path"] = str(markdown_path)
    agent.setup(settings)
    if markdown_source == "path":
        # Setup freezes the validated bytes: a later file edit cannot inject
        # native agent options that override the top-level request budget.
        markdown_path.write_text("---\nmax_tokens: 1024\n---\nReturn 23.")
    try:
        response = agent.solve(
            BenchmarkTask("request-contract", "Compute 11 + 12.", "23")
        )
        assert response.answer == answer
        assert response.token_usage["prompt_tokens"] == 9
        assert response.token_usage["completion_tokens"] == 2
        assert response.token_usage["cache_read_tokens"] == 3
        assert response.token_usage["reasoning_tokens"] == 1
        inventory = json.loads(
            response.workspace_file_contents["memory/opencode_db_files.json"]
        )
        assert any(item["path"] == "data/opencode.db" for item in inventory["files"])
        summary = json.loads(
            response.workspace_file_contents["memory/opencode.db.summary.json"]
        )
        assert any(
            table["name"] == "session" and table["row_count"]
            for table in summary["tables"]
        )
    finally:
        agent.teardown()
        server.shutdown()
        server.server_close()
        worker.join()
    assert len(requests) == 1
    path, body = requests[0]
    assert path == "/v1/chat/completions"
    assert body["model"] == "request-contract-model"
    assert body["max_tokens"] == 128
    assert body["temperature"] == 0.2
    assert body["top_p"] == 0.9
    assert body["top_k"] == 20
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["stream"] is True
    assert "native-contract-marker" in json.dumps(body["messages"])
    assert not body.get("tools")
    environment = observed[-1]["env"]
    assert "OPENCODE_CONFIG" not in environment
    assert "OPENCODE_CONFIG_CONTENT" not in environment
    assert not (tmp_path / "ambient-data").exists()
    for kind in ("DATA", "CACHE", "STATE", "CONFIG"):
        assert Path(environment[f"XDG_{kind}_HOME"]).is_relative_to(observed[-1]["cwd"])
    assert not Path(observed[-1]["cwd"]).exists()
