"""The custom SDK route must advertise the reasoning level it dispatches."""

import pytest

from alphadiana.harness._native.deploy.bridge import deepseek_patches


@pytest.mark.parametrize(
    "model,effort,expected",
    [
        ("gpt-6-luna", "medium", {"medium": "medium"}),
        ("gpt-6-luna", None, None),
        ("qwen3.8-27b-fp8", "medium", None),
    ],
)
def test_custom_openai_reasoning_catalog(model, effort, expected):
    config = {
        "model_api": "openai-completions",
        "api_base": "http://fixture.invalid/v1",
        "model": model,
        "context_window": 131072,
    }
    if effort is not None:
        config["reasoning"] = effort
    (patch,) = deepseek_patches(config)
    (plugin,) = patch["insert"]
    (entry,) = plugin["config"]["providers"]["diana-gateway"]["models"]
    assert entry["id"] == model
    assert entry["contextWindow"] == 131072
    assert entry.get("reasoningEfforts") == expected
