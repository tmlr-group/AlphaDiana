"""Regression coverage for native harness review: bridge through persistence."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from alphadiana.results.store import ResultStore
from alphadiana.benchmarks.base import BenchmarkTask
from alphacore.execution.container_runtime.podman_cli import PodmanError, PodmanResult
from alphadiana.harness._native import invocation as native
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.pi.agent import PiAgent
from alphadiana.scorer.numeric import NumericScorer

CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture",
    "api_base": "http://fixture/v1",
}


def bridge_response(tmp_path, monkeypatch, *, stderr="", config=None):
    path = Path(__file__).parents[2] / "alphadiana/harness/_native/deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("bridge_regression", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    message = {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "Check the sum before answering."},
            {"type": "text", "text": "4"},
        ],
        "stopReason": "stop",
    }
    monkeypatch.setattr(
        bridge.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            stdout=json.dumps({"type": "message_end", "message": message}),
            stderr=stderr,
        ),
    )
    return bridge.pi_run({"config": config or CONFIG, "problem": "2+2?"})


def test_callback_failure_rejects_successful_model_answer(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="extension failed"):
        bridge_response(
            tmp_path,
            monkeypatch,
            stderr="Extension error (session_start): candidate failed\n",
        )


def test_pi_thinking_survives_result_and_trace_persistence(tmp_path, monkeypatch):
    response = AgentResponse(**bridge_response(tmp_path, monkeypatch))
    task = BenchmarkTask(task_id="reasoning", problem="2+2?", ground_truth="4")
    store = ResultStore(str(tmp_path / "results"), "review")
    store.append(task, response, NumericScorer().score(task, response))
    row = store.load()[0]
    assert (
        row["reasoning_trajectory"][0]["content"] == "Check the sum before answering."
    )
    trace = json.loads(
        (store.artifacts_dir / "reasoning/agent/normalized_trace.json").read_text()
    )
    assert trace["reasoning_steps"][0]["content"] == "Check the sum before answering."
    assert store.completed_task_ids() == {"reasoning"}


def test_pi_model_uses_explicit_provider_context_window(tmp_path, monkeypatch):
    bridge_response(
        tmp_path,
        monkeypatch,
        config={**CONFIG, "context_window": 49152, "max_tokens": 32768},
    )
    payload = json.loads((tmp_path / "home/.pi/agent/models.json").read_text())
    model = payload["providers"]["diana"]["models"][0]
    assert model["contextWindow"] == 49152
    assert model["maxTokens"] == 32768


class Runtime:
    def rootless(self):
        return True

    def host_loopback_network(self, *, timeout=None):
        return "slirp4netns:allow_host_loopback=true"

    def image_exists(self, image):
        return True

    def create(self, image, **kwargs):
        self.mount = Path(kwargs["volumes"][0].split(":")[0])

    def start_attached(self, *args, **kwargs):
        return SimpleNamespace(
            stdout=json.dumps({"answer": "4", "finish_reason": "stop"})
        )

    def stop(self, *args, **kwargs):
        pass

    def rm(self, *args, **kwargs):
        self.removed = True


def test_nested_public_attachments_ignore_restrictive_umask(monkeypatch):
    class Inspect(Runtime):
        def start_attached(self, *args, **kwargs):
            for path in [self.mount, *self.mount.rglob("*")]:
                assert path.stat().st_mode & 0o777 == (
                    0o755 if path.is_dir() else 0o644
                )
            assert (
                self.mount / "attachments/nested/input.txt"
            ).read_bytes() == b"public input"
            return super().start_attached(*args, **kwargs)

    monkeypatch.setattr(native, "PodmanCLI", Inspect)
    agent = PiAgent()
    agent.setup(CONFIG)
    old = os.umask(0o077)
    try:
        agent.solve(
            BenchmarkTask(
                "input",
                "read input",
                "private",
                attachments={
                    "nested/input.txt": b"public input",
                },
            )
        )
    finally:
        os.umask(old)
    assert agent.runtime.removed


@pytest.mark.parametrize("phase", ["task", "create", "provider"])
def test_only_owned_task_deadline_is_completed_zero(tmp_path, monkeypatch, phase):
    class Deadline(Runtime):
        def create(self, *args, **kwargs):
            if phase == "create":
                raise PodmanError(
                    PodmanResult(("podman", "create"), 124, "", "timeout")
                )
            return super().create(*args, **kwargs)

        def start_attached(self, *args, **kwargs):
            if phase == "task":
                raise PodmanError(PodmanResult(("podman", "start"), 124, "", "timeout"))
            raise PodmanError(
                PodmanResult(
                    ("podman", "start"),
                    1,
                    "",
                    '{"error":"TimeoutError","stage":"execution"}',
                )
            )

    monkeypatch.setattr(native, "PodmanCLI", Deadline)
    agent = PiAgent()
    agent.setup(CONFIG)
    task = BenchmarkTask("deadline", "2+2?", "4")
    if phase != "task":
        with pytest.raises(native.NativeHarnessError):
            agent.solve(task)
    else:
        response = agent.solve(task)
        assert response.finish_reason == "timeout"
        assert response.metadata["native_harness_timeout_scored_zero"] is True
        store = ResultStore(str(tmp_path), "timeout")
        store.append(task, response, NumericScorer().score(task, response))
        row = store.load()[0]
        assert row["score"] == 0 and row["correct"] is False
        assert row["score_status"] == "valid_scored"
        assert store.completed_task_ids() == {"deadline"}
    assert agent.runtime.removed


def test_native_import_does_not_initialize_optional_dataset_runtime():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from alphadiana.workflows.runner import Runner; "
            "from alphadiana.harness._native.invocation import validate_config; "
            "assert 'datasets' not in sys.modules; assert 'pyarrow.dataset' not in sys.modules",
        ],
        check=True,
        timeout=30,
    )


def test_captured_deepseek_usage_and_tools_survive_persistence(tmp_path):
    path = Path(__file__).parents[2] / "alphadiana/harness/_native/deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("bridge_events", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    events = json.loads(
        (Path(__file__).parents[1] / "fixtures/native_deepseek_events.json").read_text()
    )
    trajectory, usage = bridge.deepseek_events(events)
    assert usage == {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}
    response = AgentResponse(
        answer="0",
        trajectory=trajectory,
        token_usage=usage,
        response_json={"native_events": events},
        finish_reason="stop",
    )
    task = BenchmarkTask("tools", "Read marker with shell.", "0")
    store = ResultStore(str(tmp_path / "results"), "review")
    store.append(task, response, NumericScorer().score(task, response))
    row = store.load()[0]
    assert row["token_usage"] == usage
    trace = json.loads(
        (store.artifacts_dir / "tools/agent/normalized_trace.json").read_text()
    )
    calls = [call for step in trace["steps"] for call in step.get("tool_calls", [])]
    results = [
        result for step in trace["steps"] for result in step.get("tool_results", [])
    ]
    assert len(calls) == len(results) == 1
    assert calls[0]["id"] == results[0]["tool_use_id"] == "fixture_call"
    assert calls[0]["tool"] == "bash" and "command" in calls[0]["input"]
    assert "TOOL_RAN" in results[0]["content"] and not results[0]["is_error"]
    assert row["response_json"]["native_events"] == events


@pytest.mark.parametrize("answer", ["4", ""])
def test_token_limit_is_scored_instead_of_protocol_error(tmp_path, monkeypatch, answer):
    class Length(Runtime):
        def start_attached(self, *args, **kwargs):
            return SimpleNamespace(
                stdout=json.dumps({"answer": answer, "finish_reason": "length"})
            )

    monkeypatch.setattr(native, "PodmanCLI", Length)
    agent = PiAgent()
    agent.setup(CONFIG)
    response = agent.solve(BenchmarkTask("length", "2+2?", "4"))
    task = BenchmarkTask("length", "2+2?", "4")
    store = ResultStore(str(tmp_path / "results"), "review")
    store.append(task, response, NumericScorer().score(task, response))
    row = store.load()[0]
    assert row["score"] == (1.0 if answer else 0.0)
    assert row["score_status"] == "valid_scored" and row["finish_reason"] == "length"
    assert store.completed_task_ids() == {"length"}


def test_deepseek_cached_prompt_usage_matches_observed_sdk_accounting():
    path = Path(__file__).parents[2] / "alphadiana/harness/_native/deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("bridge_cached_usage", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    # Captured from the pinned SDK's real local Qwen3 run: inputTokens excludes
    # cache hits, while totalTokens includes them. Chunks repeat message usage.
    values = {"inputTokens": 85, "outputTokens": 147, "totalTokens": 1366, "cacheReadTokens": 1134}
    events = [
        {"type": "assistant/chunk", "data": {"usage": values}},
        {"type": "assistant/message", "data": {"message": {"content": []}, "usage": values}},
        {"type": "assistant/message", "data": {"message": {"content": []}, "usage": {
            "inputTokens": 3, "cacheReadTokens": 2, "cacheWriteTokens": 1,
            "outputTokens": 7, "totalTokens": 13,
        }}},
    ]
    _, usage = bridge.deepseek_events(events)
    assert usage == {
        "prompt_tokens": 1225, "completion_tokens": 154, "total_tokens": 1379,
        "cache_read_tokens": 1136, "cache_write_tokens": 1,
    }
    assert usage["prompt_tokens"] + usage["completion_tokens"] == usage["total_tokens"]


def test_native_protocol_failure_keeps_redacted_partial_evidence(tmp_path, monkeypatch):
    payload = {
        "answer": "",
        "finish_reason": "incomplete",
        "trajectory": [{"role": "assistant", "content": "partial with fixture-secret"}],
        "token_usage": {"prompt_tokens": 1219, "completion_tokens": 147, "total_tokens": 1366},
        "response_json": {
            "native_events": [
                {
                    "type": "llm/retry",
                    "cause": "request timed out",
                    "api_key": "other-secret",
                    "text": "fixture-secret",
                }
            ]
        },
    }

    class Partial(Runtime):
        def start_attached(self, *args, **kwargs):
            return SimpleNamespace(stdout=json.dumps(payload))

    monkeypatch.setattr(native, "PodmanCLI", Partial)
    agent = PiAgent()
    agent.setup({**CONFIG, "api_key": "fixture-secret"})
    task = BenchmarkTask("partial", "public", "private")
    with pytest.raises(native.NativeHarnessError) as failure:
        agent.solve(task)
    response = failure.value.partial_response
    assert response.answer is None
    assert response.token_usage == payload["token_usage"]
    assert response.trajectory == [{"role": "assistant", "content": "partial with <redacted>"}]
    retained = json.dumps(response.response_json)
    assert "fixture-secret" not in retained and "other-secret" not in retained
    assert response.response_json["native_partial_response"]["finish_reason"] == "incomplete"
    assert not agent._containers
    store = ResultStore(str(tmp_path), "partial")
    store.append_error(task, error={"error_type": failure.value.error_type}, response=response)
    record = store.load()[0]
    assert record["score_status"] == "runtime_error"
    assert record["error"]["error_type"] == "native_harness_protocol"
    assert record["score"] is None and record["correct"] is None
    assert record["token_usage"] == payload["token_usage"]
    assert record["response_json"] == response.response_json


@pytest.mark.parametrize("native_reason,accepted", [("max-tokens", True), ("provider-error", False)])
def test_observed_deepseek_max_tokens_translates_only_known_sdk_reason(tmp_path, monkeypatch, native_reason, accepted):
    from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent

    path = Path(__file__).parents[2] / "alphadiana/harness/_native/deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("bridge_sdk_finish", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    events = [{"type": "assistant/message", "data": {
        "message": {"content": [{"type": "text", "text": "To explain the process of summing the"}]},
        "usage": {"inputTokens": 12, "cacheReadTokens": 1137, "outputTokens": 8, "totalTokens": 1157},
    }}]

    class SDK:
        def __init__(self, **options):
            assert options["max_tokens"] == 8

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def run(self, *args, **kwargs):
            return SimpleNamespace(events=events, final_response="To explain the process of summing the", finish_reason=native_reason)

    monkeypatch.setitem(sys.modules, "deepseek_harness", SimpleNamespace(DeepSeekHarness=SDK))
    payload = bridge.deepseek_run({"config": {**CONFIG, "max_tokens": 8}, "problem": "public"})
    assert payload["response_json"]["native_finish_reason"] == native_reason

    class CompletedBridge(Runtime):
        def start_attached(self, *args, **kwargs):
            return SimpleNamespace(stdout=json.dumps(payload))

    monkeypatch.setattr(native, "PodmanCLI", CompletedBridge)
    agent = DeepSeekHarnessAgent()
    agent.setup(CONFIG)
    if not accepted:
        with pytest.raises(native.NativeHarnessError):
            agent.solve(BenchmarkTask("limit", "public", "private"))
        return
    response = agent.solve(BenchmarkTask("limit", "public", "private"))
    assert response.finish_reason == "length"
    assert response.token_usage["prompt_tokens"] == 1149
    assert response.response_json["native_events"] == events
    assert response.response_json["native_finish_reason"] == "max-tokens"
