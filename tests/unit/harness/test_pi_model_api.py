"""Pi's provider API type comes from model_api; chat/completions stays the default."""

import json
from types import SimpleNamespace

import pytest

from alphadiana.harness._native.deploy import bridge
from alphadiana.harness._native.invocation import validate_config


def config(**overrides):
    return {
        "image": "sha256:" + "a" * 64,
        "model": "fixture",
        "api_base": "http://localhost:1/v1",
        "max_tokens": 32000,
        "context_window": 65536,
        **overrides,
    }


def provider_api(tmp_path, monkeypatch, settings):
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = []

    def native(*args, **kwargs):
        models = json.loads((tmp_path / ".pi" / "agent" / "models.json").read_text())
        seen.append(models["providers"]["diana"]["api"])
        message = {"role": "assistant", "content": [{"type": "text", "text": "ok"}], "stopReason": "stop"}
        return SimpleNamespace(stderr="", stdout=json.dumps({"type": "message_end", "message": message}), returncode=0)

    monkeypatch.setattr(bridge.subprocess, "run", native)
    validate_config(settings)
    assert bridge.pi_run({"config": settings, "problem": "fixture"})["answer"] == "ok"
    return seen[0]


def test_default_provider_api_is_chat_completions(tmp_path, monkeypatch):
    assert provider_api(tmp_path, monkeypatch, config()) == "openai-completions"


def test_responses_api_is_written_to_the_provider(tmp_path, monkeypatch):
    settings = config(model_api="openai-responses")
    assert provider_api(tmp_path, monkeypatch, settings) == "openai-responses"


@pytest.mark.parametrize("api", ["openai", "anthropic-messages", "", None])
def test_unknown_provider_api_fails_before_launch(api):
    with pytest.raises(ValueError, match="model_api"):
        validate_config(config(model_api=api))


def test_runtime_settings_keep_chat_completions():
    runtime = {
        "context_window": 65536,
        "output_budget": "remaining_context",
        "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
        "reasoning": "medium",
        "compaction": {"enabled": True, "reserve_tokens": 16384, "keep_recent_tokens": 20000},
        "transient_retries": 3,
    }
    settings = config(runtime_settings=runtime, reasoning="medium")
    del settings["max_tokens"]
    validate_config(settings)
    with pytest.raises(ValueError, match="model_api openai-completions"):
        validate_config({**settings, "model_api": "openai-responses"})
