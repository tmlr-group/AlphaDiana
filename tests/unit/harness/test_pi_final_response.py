"""Real pinned CLI, constructed reasoning-only responses; no model/GPU calls."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from alphadiana.harness._native.deploy.bridge import (
    pi_run,
    validate_pi_final_response_retries,
)


@pytest.mark.parametrize("value", [True, -1, 3, 1.0, "1", None])
def test_invalid_retries(value):
    with pytest.raises(ValueError, match="final_response_retries"):
        validate_pi_final_response_retries({"final_response_retries": value})


@pytest.mark.parametrize(
    "patch,harness",
    [
        ({}, "pi"),
        ({"max_turns": True}, "pi"),
        ({"max_turns": 2}, "deepseek"),
        ({"max_turns": 2, "training": {}}, "pi"),
    ],
)
def test_incompatible_capture_or_budget(patch, harness):
    with pytest.raises(ValueError, match="final_response_retries"):
        validate_pi_final_response_retries(
            {"final_response_retries": 1, **patch}, harness
        )


@pytest.mark.parametrize(
    "retries,max_turns,always_empty,expected_calls,finish_reason",
    [
        (1, 20, False, 2, "stop"),
        (0, 20, False, 1, "stop"),
        (1, 1, False, 1, "stop"),
        (1, 20, True, 2, "stop"),
        (1, 20, True, 1, "length"),
    ],
)
@pytest.mark.parametrize("progress_logging", [False, True])
def test_native_delivery_retry(
    tmp_path,
    monkeypatch,
    retries,
    max_turns,
    always_empty,
    expected_calls,
    finish_reason,
    progress_logging,
    capsys,
):
    sdk = os.environ.get("ALPHAHEBE_TEST_PI_SDK")
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not sdk or not node:
        pytest.skip("Pinned SDK and Node required")
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            empty = len(requests) == 1 or always_empty
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, finish in [
                (
                    {
                        "role": "assistant",
                        "reasoning_content" if empty else "content": "analysis only"
                        if empty
                        else "FINAL SOURCE",
                    },
                    None,
                ),
                ({}, finish_reason),
            ]:
                self.wfile.write(
                    (
                        "data: "
                        + json.dumps(
                            {
                                "id": "fixture",
                                "object": "chat.completion.chunk",
                                "model": "fixture",
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": delta,
                                        "finish_reason": finish,
                                    }
                                ],
                            }
                        )
                        + "\n\n"
                    ).encode()
                )
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(Path(node).parent) + os.pathsep + os.environ["PATH"])
    try:
        result = pi_run(
            {
                "problem": "Deliver final source.",
                "work_dir": str(tmp_path),
                "config": {
                    "model": "fixture",
                    "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                    "pi_bin": str(Path(sdk) / "dist/cli.js"),
                    "timeout": 30,
                    "max_turns": max_turns,
                    "final_response_retries": retries,
                    "reasoning": "high",
                    "progress_logging": progress_logging,
                },
            }
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert len(requests) == expected_calls
    assert result["answer"] == (
        "FINAL SOURCE" if expected_calls == 2 and not always_empty else ""
    )
    if expected_calls == 2:
        assert "final visible answer" in json.dumps(requests[1]["messages"])
        assert any(
            message.get("role") == "user"
            and "analysis only" in json.dumps(message.get("content"))
            for message in requests[1]["messages"]
        )
        assert result["response_json"]["final_response_delivery"] == {"retries": 1}
    assert not list((tmp_path / ".pi" / "agent").glob("final-response-*.json"))
    observations = capsys.readouterr().err
    if progress_logging:
        assert '"kind": "thinking"' in observations
        assert '"kind": "assistant_end"' in observations
        if result["answer"]:
            assert '"kind": "assistant_text"' in observations
    else:
        assert "DIANA_PI_PROGRESS" not in observations
