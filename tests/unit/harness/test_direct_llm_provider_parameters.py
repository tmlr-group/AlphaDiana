"""Providers without sampling controls must not receive rejected fields."""

from types import SimpleNamespace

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


def test_128k_profile_disables_both_client_deadlines(monkeypatch):
    from pathlib import Path
    import yaml

    path = Path(__file__).resolve().parents[3] / "configs/flashinfer_bench/qwen38_no_thinking_128k.yaml"
    config = yaml.safe_load(path.read_text())["agent"]["config"]
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: None)
    agent = DirectLLMAgent()
    agent.setup(config)
    assert agent._request_timeout is agent._stream_total_timeout is None
    assert agent._max_tokens == 131072
    assert agent._extra_body["chat_template_kwargs"]["enable_thinking"] is False
