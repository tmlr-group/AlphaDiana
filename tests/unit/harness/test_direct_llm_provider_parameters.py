"""Providers without sampling controls must not receive rejected fields."""

from types import SimpleNamespace

import httpx
import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.direct_llm.agent import DirectLLMAgent


def test_explicit_null_temperature_omits_sampling_controls(monkeypatch):
    observed = {}

    def create(**kwargs):
        observed.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="\\boxed{2}", model_extra={}),
                    finish_reason="stop",
                    logprobs=None,
                )
            ],
            usage=None,
        )

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: client)
    agent = DirectLLMAgent()
    agent.setup(
        {
            "model": "provider-model",
            "temperature": None,
            "top_p": None,
            "max_completion_tokens": 131072,
            "stream": False,
            "capture_logprobs": False,
        }
    )
    response = agent.solve(
        BenchmarkTask(task_id="small", problem="1+1?", ground_truth="2")
    )
    assert response.answer == "2"
    assert "temperature" not in observed
    assert "top_p" not in observed
    assert "max_tokens" not in observed
    assert "logprobs" not in observed
    assert observed["max_completion_tokens"] == 131072


def test_null_request_timeout_disables_sdk_and_inherited_stream_deadline():
    agent = DirectLLMAgent()
    agent.setup({
        "model": "cpu-fixture", "api_base": "https://cpu-fixture.invalid/v1",
        "api_key": "fixture", "request_timeout": None,
    })
    try:
        assert agent._request_timeout is None
        assert agent._stream_total_timeout is None
        assert agent._client.timeout is None
    finally:
        agent.teardown()


def test_omitted_timeouts_keep_existing_defaults():
    agent = DirectLLMAgent()
    agent.setup({
        "model": "cpu-fixture", "api_base": "https://cpu-fixture.invalid/v1",
        "api_key": "fixture",
    })
    try:
        assert agent._request_timeout == 600
        assert agent._stream_total_timeout == 600
    finally:
        agent.teardown()


def test_teardown_closes_the_owned_sync_client():
    agent = DirectLLMAgent()
    agent.setup({"model": "fixture", "api_base": "https://fixture.invalid/v1", "api_key": "fixture"})
    client = agent._client
    try:
        assert not client.is_closed()
        agent.teardown()
        assert client.is_closed()
        agent.teardown()
    finally:
        client.close()


def test_failed_reconfiguration_closes_the_previous_client():
    agent = DirectLLMAgent()
    config = {"model": "fixture", "api_base": "https://fixture.invalid/v1", "api_key": "fixture"}
    agent.setup(config)
    client = agent._client
    try:
        with pytest.raises(ValueError, match="logprobs_format"):
            agent.setup({**config, "logprobs_format": "invalid"})
        assert client.is_closed()
    finally:
        client.close()


def test_failed_sdk_construction_closes_the_owned_transport(monkeypatch):
    transports = []

    class RecordingClient(httpx.Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            transports.append(self)

    monkeypatch.setattr(httpx, "Client", RecordingClient)
    try:
        with pytest.raises(Exception, match="Invalid port") as error:
            DirectLLMAgent().setup(
                {"model": "fixture", "api_base": "http://fixture.invalid:bad", "api_key": "fixture"}
            )
        assert type(error.value).__name__ == "InvalidURL"
        assert len(transports) == 1
        assert transports[0].is_closed
    finally:
        for transport in transports:
            transport.close()


def test_128k_profile_disables_both_client_deadlines(monkeypatch):
    from pathlib import Path
    import yaml

    path = (
        Path(__file__).resolve().parents[3]
        / "configs/experiments/flashinfer_bench/qwen38_no_thinking_128k.yaml"
    )
    config = yaml.safe_load(path.read_text())["agent"]["config"]
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: None)
    agent = DirectLLMAgent()
    agent.setup(config)
    assert agent._request_timeout is agent._stream_total_timeout is None
    assert agent._max_tokens == 131072
    assert agent._extra_body["chat_template_kwargs"]["enable_thinking"] is False
