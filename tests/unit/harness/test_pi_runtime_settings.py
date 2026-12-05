"""Shared runtime resolution and strict native contract regressions."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import importlib.util

_bridge = Path(__file__).parents[3] / "alphadiana/harness/_native/deploy/bridge.py"
_spec = importlib.util.spec_from_file_location("pi_native_bridge", _bridge)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
validate_pi_runtime_settings = _module.validate_pi_runtime_settings
pi_run = _module.pi_run


def runtime_settings():
    return {
        "context_window": 262144,
        "output_budget": "remaining_context",
        "reasoning": "xhigh",
        "sampling": {"temperature": 0, "top_p": 1, "seed": 7},
        "compaction": {
            "enabled": True,
            "reserve_tokens": 32144,
            "keep_recent_tokens": 20000,
        },
        "transient_retries": 3,
    }


def test_public_runtime_validation_rejects_two_sampling_authorities():
    from alphadiana.harness import native

    config = {
        "context_window": 262144,
        "reasoning": "xhigh",
        "sampling_params": {"temperature": 0},
    }
    with pytest.raises(ValueError, match="conflicting sampling"):
        native.validate_pi_runtime_settings(runtime_settings(), config)


def test_public_final_delivery_validation_preserves_training_guard():
    from alphadiana.harness import native

    for training in ({}, True):
        with pytest.raises(ValueError, match="training capture"):
            native.validate_pi_final_response_retries(
                {"max_turns": 20, "final_response_retries": 1, "training": training}
            )


def test_valid_runtime_settings():
    value = runtime_settings()
    assert (
        validate_pi_runtime_settings(
            value, {"context_window": 262144, "reasoning": "xhigh"}
        )
        == value
    )


def test_optional_tokenize_attempt_timeout():
    value = {**runtime_settings(), "tokenize_timeout_s": 120}
    assert (
        validate_pi_runtime_settings(
            value, {"context_window": 262144, "reasoning": "xhigh"}
        )
        == value
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"max_tokens": 81920},
        {"thinking_budget": 8192},
        {"context_window": 131072},
        {"reasoning": "medium"},
        {"training": {"enabled": True}},
    ],
)
def test_conflicting_native_configuration(patch):
    config = {"context_window": 262144, "reasoning": "xhigh", **patch}
    with pytest.raises(ValueError):
        validate_pi_runtime_settings(runtime_settings(), config)


@pytest.mark.parametrize(
    "key,value",
    [
        ("transient_retries", True),
        ("transient_retries", -1),
        ("tokenize_retries", True),
        ("tokenize_retries", -1),
        ("tokenize_retries", 11),
        ("tokenize_retries", None),
        ("tokenize_timeout_s", 0),
        ("tokenize_timeout_s", True),
        ("tokenize_timeout_s", float("inf")),
        ("sampling", {"temperature": 0, "top_p": 1, "seed": True}),
        (
            "compaction",
            {"enabled": True, "reserve_tokens": 250000, "keep_recent_tokens": 20000},
        ),
        ("output_budget", "fixed"),
        ("unexpected", True),
    ],
)
def test_invalid_runtime_settings(key, value):
    settings = {**runtime_settings(), key: value}
    with pytest.raises(ValueError):
        validate_pi_runtime_settings(
            settings, {"context_window": 262144, "reasoning": "xhigh"}
        )


def test_js_request_policy():
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not node:
        pytest.skip("Set ALPHAHEBE_TEST_NODE for the installed Node runtime")
    result = subprocess.run(
        [node, str(Path(__file__).with_suffix(".mjs"))],
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "assertions passed" in result.stdout


@pytest.mark.parametrize("bad_capacity", [False, True])
def test_native_pi_real_sdk_policy(tmp_path, monkeypatch, bad_capacity):
    """Pinned CLI + real extension + constructed provider; no GPU/model call."""

    sdk = os.environ.get("ALPHAHEBE_TEST_PI_SDK")
    node = os.environ.get("ALPHAHEBE_TEST_NODE")
    if not sdk or not node:
        pytest.skip("Set SDK and Node paths for the pinned runtime test")
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            if self.path == "/tokenize":
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "count": 321,
                            "max_model_len": 131072 if bad_capacity else 262144,
                        }
                    ).encode()
                )
            else:
                requests.append(body)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for choice in [
                    {
                        "delta": {"role": "assistant", "content": "compatibility ok"},
                        "finish_reason": None,
                    },
                    {"delta": {}, "finish_reason": "stop"},
                ]:
                    self.wfile.write(
                        (
                            "data: "
                            + json.dumps(
                                {
                                    "id": "fixture",
                                    "object": "chat.completion.chunk",
                                    "model": "fixture",
                                    "choices": [{"index": 0, **choice}],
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
        request = {
            "problem": "Reply briefly without tools.",
            "work_dir": str(tmp_path),
            "config": {
                "model": "fixture",
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "pi_bin": str(Path(sdk) / "dist/cli.js"),
                "timeout": 30,
                "context_window": 262144,
                "reasoning": "xhigh",
                "thinking_level_map": {"xhigh": "xhigh"},
                "runtime_settings": runtime_settings(),
            },
        }
        if bad_capacity:
            with pytest.raises(RuntimeError, match="no partial answer"):
                pi_run(request)
            assert not requests, (
                "Invalid context policy must abort before model generation"
            )
            return
        result = pi_run(request)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert result["answer"] == "compatibility ok"
    assert len(requests) == 1
    assert (
        requests[0].get("max_tokens", requests[0].get("max_completion_tokens"))
        == 262144 - 321
    )
    assert (
        requests[0]["seed"] == 7
        and requests[0]["top_p"] == 1
        and requests[0]["temperature"] == 0
    )
    assert requests[0]["chat_template_kwargs"]["reasoning_effort"] == "xhigh"
    assert requests[0]["messages"][-1]["content"].startswith("[Diana token budget]")
    assert (
        "Remaining context before this notice: 261823 tokens"
        in requests[0]["messages"][-1]["content"]
    )
    assert result["response_json"]["runtime_budgets"][0]["prompt_tokens"] == 321
    assert result["response_json"]["runtime_budgets"][0]["tokenize_attempts"] == 2
