"""Pi 1.5.0 retry and tool-boundary contracts against an offline SSE provider."""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from alphadiana.harness._native.deploy.bridge import pi_run


def _tool_call(call_id, command):
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "index": 0,
                "id": call_id,
                "type": "function",
                "function": {
                    "name": "bash",
                    "arguments": json.dumps({"command": command}),
                },
            }
        ],
    }


@pytest.mark.parametrize(
    ("failure", "transient_retries", "recovers"),
    [
        ("502", 1, True),
        ("503", 1, True),
        ("stream_error", 1, True),
        ("early_eof", 1, True),
        ("early_eof", 0, False),
        ("400", 1, False),
    ],
)
def test_real_pi_generation_retry_does_not_reexecute_tools(
    tmp_path, monkeypatch, failure, transient_retries, recovers
):
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    sdk = os.environ.get("ALPHAHEBE_TEST_PI_SDK")
    if not node or not sdk:
        pytest.skip("Set Node and pinned Pi 1.5.0 SDK paths")
    calls = []

    class MockProvider(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send_sse(self, frames, *, done=True):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            data = ["data: " + json.dumps(frame) + "\n\n" for frame in frames]
            if done:
                data.append("data: [DONE]\n\n")
            self.wfile.write("".join(data).encode())

        @staticmethod
        def _chunk(delta, finish_reason=None):
            return {
                "id": "offline-fixture",
                "object": "chat.completion.chunk",
                "model": "fixture",
                "choices": [
                    {"index": 0, "delta": delta, "finish_reason": finish_reason}
                ],
            }

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/tokenize":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"count":321,"max_model_len":131072}')
                return
            calls.append(body)
            if len(calls) == 1:
                self._send_sse(
                    [
                        self._chunk(
                            _tool_call(
                                "successful-tool", "printf 'once\\n' >> evidence.txt"
                            )
                        ),
                        self._chunk({}, "tool_calls"),
                    ]
                )
            elif len(calls) == 2:
                if failure.isdigit():
                    self.send_response(int(failure))
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(
                        b'{"error":{"message":"fixture request rejected"}}'
                    )
                    return
                frames = [
                    self._chunk({"role": "assistant", "content": "ABANDONED"}),
                    self._chunk(
                        _tool_call(
                            "abandoned-tool", "printf 'duplicate\\n' >> evidence.txt"
                        )
                    ),
                ]
                if failure == "stream_error":
                    frames.append(
                        {
                            "error": {
                                "message": "upstream request failed",
                                "code": "server_error",
                            }
                        }
                    )
                self._send_sse(frames, done=False)
            else:
                self._send_sse(
                    [
                        self._chunk(
                            {"role": "assistant", "content": "verified answer"}
                        ),
                        self._chunk({}, "stop"),
                    ]
                )

    context_window = 131072
    with ThreadingHTTPServer(("127.0.0.1", 0), MockProvider) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv(
            "PATH", str(Path(node).parent) + os.pathsep + os.environ["PATH"]
        )
        request = {
            "problem": "Run the shell fixture and give a final answer.",
            "work_dir": str(tmp_path),
            "config": {
                "model": "fixture",
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "pi_bin": str(Path(sdk) / "dist/cli.js"),
                "timeout": 20,
                "context_window": context_window,
                "reasoning": "medium",
                "runtime_settings": {
                    "context_window": context_window,
                    "output_budget": "remaining_context",
                    "reasoning": "medium",
                    "sampling": {
                        "temperature": 1,
                        "top_p": 0.95,
                        "top_k": 20,
                        "seed": 0,
                    },
                    "compaction": {
                        "enabled": True,
                        "reserve_tokens": 16384,
                        "keep_recent_tokens": 20000,
                    },
                    "transient_retries": transient_retries,
                },
            },
        }
        try:
            if recovers:
                result = pi_run(request)
                assert result["answer"] == "verified answer"
                assert result["finish_reason"] == "stop"
                starts = [
                    event
                    for event in result["response_json"]["native_events"]
                    if event["type"] == "tool_execution_start"
                ]
                assert [start["toolCallId"] for start in starts] == ["successful-tool"]
                trajectory = json.dumps(result["trajectory"])
                assert "successful-tool" in trajectory
                assert "abandoned-tool" not in trajectory
                assert "ABANDONED" not in trajectory
                if failure in {"stream_error", "early_eof"}:
                    assert "ABANDONED" in json.dumps(
                        result["response_json"]["native_events"]
                    ), "Raw audit events must retain evidence of the failed attempt"
            else:
                with pytest.raises(
                    RuntimeError, match="Pi model request did not complete"
                ):
                    pi_run(request)
        finally:
            server.shutdown()
            thread.join()

    assert (tmp_path / "evidence.txt").read_text() == "once\n"
    assert len(calls) == (3 if recovers else 2)
    assert any(message["role"] == "tool" for message in calls[1]["messages"])
    if recovers:
        assert calls[2]["messages"] == calls[1]["messages"]
