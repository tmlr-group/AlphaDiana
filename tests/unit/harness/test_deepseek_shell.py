"""Explicit native DeepSeek shell selection, including actual pinned Mac SDK tools."""

import importlib.util
import json
import os
import shlex
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import psutil

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native import configuration
from alphadiana.harness._native.invocation import NativeHarnessError
from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent
from alphadiana.testing.native_model_fixture import model_server


CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture-v1",
    "api_base": "http://model.invalid/v1",
}


@pytest.mark.parametrize("mode", [None, True, 1, {}, [], "unknown"])
def test_shell_mode_rejects_invalid_values(mode):
    with pytest.raises(ValueError, match="shell_mode"):
        configuration.validate_config(
            {**CONFIG, "shell_mode": mode}, harness="deepseek_harness"
        )


def test_pi_cannot_silently_accept_deepseek_shell_mode():
    with pytest.raises(ValueError, match="only by DeepSeek"):
        configuration.validate_config(
            {**CONFIG, "shell_mode": "subprocess"}, harness="pi"
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_retries", True),
        ("request_retries", -1),
        ("request_retries", 0.5),
        ("request_retries", 9007199254740992),
        ("stream_idle_timeout", None),
        ("stream_idle_timeout", True),
        ("stream_idle_timeout", 0),
        ("stream_idle_timeout", float("inf")),
        ("stream_idle_timeout", 121),
    ],
)
def test_deepseek_request_limits_reject_invalid_values(field, value):
    with pytest.raises(ValueError, match=field):
        configuration.validate_config(
            {**CONFIG, field: value}, harness="deepseek_harness"
        )


@pytest.mark.parametrize(
    "field,value", [("request_retries", 0), ("stream_idle_timeout", 1)]
)
def test_request_limits_are_deepseek_only(field, value):
    with pytest.raises(ValueError, match="only by DeepSeek"):
        configuration.validate_config({**CONFIG, field: value}, harness="pi")


def test_subprocess_timeout_must_fit_the_native_sdk_timer():
    with pytest.raises(ValueError, match="SDK timer limit"):
        configuration.validate_config(
            {**CONFIG, "shell_mode": "subprocess", "timeout": 3_000_000},
            harness="deepseek_harness",
        )


@pytest.mark.parametrize("mode", [None, "persistent"])
def test_mac_persistent_shell_fails_before_capability_probe(mode, monkeypatch):
    monkeypatch.setattr(configuration.sys, "platform", "darwin")
    monkeypatch.setattr(
        configuration,
        "validate_process_settings",
        lambda *args: pytest.fail("Invalid shell must fail before a capability probe"),
    )
    config = {
        "runtime": "process",
        "model": "fixture",
        "api_base": "http://model.invalid/v1",
    }
    if mode is not None:
        config["shell_mode"] = mode
    with pytest.raises(ValueError, match="requires shell_mode=subprocess"):
        configuration.validate_config(config, harness="deepseek_harness")


def test_subprocess_patch_preserves_candidate_and_explicit_deadline():
    path = Path(configuration.__file__).parent / "deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("deepseek_shell_bridge", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    assert bridge.deepseek_patches({}) == []
    config = {**CONFIG, "model_api": "openai-completions", "runtime": "podman", "bash_timeout": 600, "timeout": None}
    configuration.validate_config(config, harness="deepseek_harness")
    assert bridge.deepseek_patches({"bash_timeout": 600}) == [
        {"id": "persistent-bash", "config": {"timeoutMs": 600_000}}
    ]
    local_bash = bridge.deepseek_patches({"bash_timeout": 600, "timeout": None, "shell_mode": "subprocess"})
    assert local_bash[2]["insert"][0]["config"]["maxTimeoutMs"] == 600_000

    fractional = bridge.deepseek_patches(
        {"shell_mode": "subprocess", "timeout": 0.0005}
    )
    assert fractional[2]["insert"][0]["config"]["maxTimeoutMs"] == 0.5
    assert bridge.deepseek_patches(
        {"request_retries": 0, "stream_idle_timeout": 1.25}
    ) == [
        {
            "id": "llm-deepseek",
            "config": {
                "retryPolicy": {"mode": "normal", "maxRetries": 0},
                "streamIdleTimeoutMs": 1250,
            },
        }
    ]
    patches = bridge.deepseek_patches(
        {"shell_mode": "subprocess", "timeout": 2.5, "candidate_entry": "candidate.ts"}
    )
    assert patches[:2] == [
        {"id": "persistent-bash", "disabled": True},
        {"id": "terminal-bash", "disabled": True},
    ]
    plugins = {item["name"]: item for item in patches[2]["insert"]}
    assert plugins["@deepseek-ai/dsh-bash-local"]["config"] == {
        "timeoutMs": 2500,
        "maxTimeoutMs": 2500,
    }
    assert plugins["@deepseek-ai/dsh-tool-bash"]["config"] == {
        "enableRunInBackground": False
    }
    assert patches[-1] == {
        "insert": [{"id": "diana-candidate", "name": "/candidate/candidate.ts"}]
    }


@pytest.mark.skipif(
    sys.platform != "darwin" or not os.environ.get("ALPHADIANA_DSH_PYTHON"),
    reason="Set ALPHADIANA_DSH_PYTHON to the pinned real SDK interpreter on this Mac",
)
@pytest.mark.parametrize(
    "scenario", ["baseline", "candidate", "command_error", "timeout"]
)
def test_actual_mac_sdk_subprocess_shell_and_cleanup(tmp_path, scenario):
    root = tmp_path / "processes"
    root.mkdir(mode=0o700)
    pid_file = tmp_path / "shell.pid"
    command = {
        "command_error": "exit 7",
        "timeout": f"echo $$ > {shlex.quote(str(pid_file))}; exec sleep 20",
    }.get(scenario)
    with model_server(shell_command=command) as (endpoint, requests):
        agent = DeepSeekHarnessAgent()
        agent.setup(
            {
                "runtime": "process",
                "dsh_python": os.environ["ALPHADIANA_DSH_PYTHON"],
                "process_root": str(root),
                "shell_mode": "subprocess",
                "model": "fixture-v1",
                "api_base": endpoint.replace("host.containers.internal", "127.0.0.1"),
                "max_tokens": 256,
                "max_turns": 3,
                "reasoning": "off",
                "request_retries": 0,
                "timeout": 3 if scenario == "timeout" else 30,
                "system_prompt": "CANDIDATE_GOOD"
                if scenario == "candidate"
                else "Use bash.",
            }
        )
        try:
            response = agent.solve(
                BenchmarkTask("shell", "Read marker with shell.", "1")
            )
        finally:
            agent.teardown()
    assert response.metadata["shell_mode"] == "subprocess"
    assert response.metadata["shell_profile"] == "sdk-minimal/subprocess-v1"
    assert response.metadata["process_ownership"] == "macos-seatbelt-label-v1"
    assert not list(root.rglob("macos-*.json"))
    assert requests
    assert requests[0]["model"] == "fixture-v1"
    assert requests[0]["max_tokens"] == 256
    if scenario == "timeout":
        assert response.finish_reason == "timeout"
        assert pid_file.is_file(), (
            "The timeout must exercise an actual running SDK tool"
        )
        assert not psutil.pid_exists(int(pid_file.read_text()))
        return
    assert response.finish_reason == "completed"
    assert len(requests) == 2
    results = [item for item in requests[-1]["messages"] if item["role"] == "tool"]
    assert results
    content = str(results[-1]["content"])
    assert "EPERM" not in content
    if scenario == "command_error":
        assert "exit code: 7" in content
    else:
        assert "TOOL_RAN" in content
        assert response.answer.strip() == ("1" if scenario == "candidate" else "0")


@pytest.mark.skipif(
    sys.platform != "darwin" or not os.environ.get("ALPHADIANA_DSH_PYTHON"),
    reason="Set ALPHADIANA_DSH_PYTHON to the pinned real SDK interpreter on this Mac",
)
@pytest.mark.parametrize("failure,retries", [("server", 0), ("server", 1), ("idle", 0)])
def test_actual_sdk_request_failure_limits_are_enforced(tmp_path, failure, retries):
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            if failure == "idle":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.flush()
                time.sleep(1)
            else:
                body = b'{"error":{"message":"fixture unavailable"}}'
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    root = tmp_path / "processes"
    root.mkdir(mode=0o700)
    agent = DeepSeekHarnessAgent()
    try:
        agent.setup(
            {
                "runtime": "process",
                "dsh_python": os.environ["ALPHADIANA_DSH_PYTHON"],
                "process_root": str(root),
                "shell_mode": "subprocess",
                "request_retries": retries,
                "stream_idle_timeout": 0.1 if failure == "idle" else 5,
                "model": "fixture-v1",
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "max_tokens": 256,
                "max_turns": 3,
                "reasoning": "off",
                "timeout": 30,
            }
        )
        with pytest.raises(NativeHarnessError) as caught:
            agent.solve(BenchmarkTask("failed", "Use bash.", "0"))
    finally:
        agent.teardown()
        server.shutdown()
        thread.join()
        server.server_close()
    assert len(requests) == 1 + retries
    assert not list(root.rglob("macos-*.json"))
    partial = caught.value.partial_response
    assert partial.answer is None
    assert partial.metadata["request_retries"] == retries
    payload = partial.response_json["native_partial_response"]
    assert payload["finish_reason"] == "error"
    events = payload["response_json"]["native_events"]
    retry_events = [event for event in events if event["type"] == "llm/retry"]
    assert len(retry_events) == retries
    expected = "TIMEOUT" if failure == "idle" else "SERVER"
    assert any(
        event["type"] == "assistant/chunk"
        and event["data"]
        .get("chunk", {})
        .get("reason", {})
        .get("failure", {})
        .get("code")
        == expected
        for event in events
    )


@pytest.mark.parametrize(
    "settings",
    [
        {"enable_thinking": "false"},
        {"enable_thinking": 0},
        {"enable_thinking": False, "reasoning": "high"},
        {"enable_thinking": True, "reasoning": "off"},
    ],
)
def test_thinking_switch_rejects_ambiguous_or_conflicting_controls(settings):
    with pytest.raises(ValueError, match="enable_thinking"):
        configuration.validate_config(
            {**CONFIG, **settings}, harness="deepseek_harness"
        )


def test_pi_rejects_deepseek_chat_template_extension():
    with pytest.raises(ValueError, match="only by DeepSeek"):
        configuration.validate_config(
            {**CONFIG, "enable_thinking": False}, harness="pi"
        )


@pytest.mark.skipif(
    sys.platform != "darwin" or not os.environ.get("ALPHADIANA_DSH_PYTHON"),
    reason="Requires the pinned actual SDK interpreter on this Mac",
)
@pytest.mark.parametrize(
    "thinking,reasoning", [(False, "off"), (True, "high"), (False, None)]
)
def test_actual_sdk_consumes_only_the_typed_chat_template_field(
    tmp_path, thinking, reasoning
):
    root = tmp_path / "processes"
    root.mkdir(mode=0o700)
    with model_server() as (endpoint, requests):
        agent = DeepSeekHarnessAgent()
        agent.setup(
            {
                "runtime": "process",
                "dsh_python": os.environ["ALPHADIANA_DSH_PYTHON"],
                "process_root": str(root),
                "shell_mode": "subprocess",
                "model": "fixture-v1",
                "api_base": endpoint.replace("host.containers.internal", "127.0.0.1"),
                "enable_thinking": thinking,
                **({"reasoning": reasoning} if reasoning is not None else {}),
                "request_retries": 0,
                "max_tokens": 256,
                "max_turns": 3,
                "timeout": 30,
            }
        )
        try:
            response = agent.solve(
                BenchmarkTask("thinking", "Read marker with shell.", "0")
            )
        finally:
            agent.teardown()
    assert response.answer.strip() == "0"
    assert response.metadata["enable_thinking"] is thinking
    assert response.metadata["thinking_extension"] == "chat-template-kwargs-v1"
    assert response.metadata["sdk_reasoning_effort"] == (reasoning or "off")
    assert requests
    for body in requests:
        assert body["chat_template_kwargs"] == {"enable_thinking": thinking}
        assert body["thinking"] == {"type": "enabled" if thinking else "disabled"}
        assert body["max_tokens"] == 256
    assert not list(root.rglob("macos-*.json"))
