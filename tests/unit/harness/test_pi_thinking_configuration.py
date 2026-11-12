"""Pi settings reach the real CLI's requests, independently of output limits."""

import copy
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from alphadiana.harness._native.deploy import bridge
from alphadiana.harness._native.invocation import validate_config


def configuration(**overrides):
    return {
        "image": "sha256:" + "1" * 64,
        "api_base": "http://127.0.0.1:1/v1",
        "model": "fixture",
        "reasoning": "medium",
        "max_tokens": 81920,
        "context_window": 131072,
        "thinking_budget": 32768,
        "thinking_level_map": {
            "minimal": None,
            "high": None,
            "xhigh": "xhigh",
            "max": None,
        },
        "model_compat": {
            "supportsDeveloperRole": False,
            "supportsReasoningEffort": False,
            "thinkingFormat": "chat-template",
            "thinkingTokenBudgetField": "thinking_token_budget",
            "chatTemplateKwargs": {
                "enable_thinking": {"$var": "thinking.enabled"},
                "preserve_thinking": True,
                "reasoning_effort": {"$var": "thinking.effort", "omitWhenOff": True},
            },
        },
        **overrides,
    }


@pytest.mark.parametrize("budget", [0, -1, True, 1.5, "32768", 81920, 90000])
def test_budget_requires_integer_and_final_output_space(budget):
    with pytest.raises(ValueError, match="thinking_budget"):
        validate_config(configuration(thinking_budget=budget))


@pytest.mark.parametrize("level", ["off", "high", "max", "unknown", None])
def test_disabled_or_unknown_level_is_rejected(level):
    with pytest.raises(ValueError):
        validate_config(configuration(reasoning=level))


def test_unknown_level_is_rejected_even_without_budget():
    config = configuration(reasoning="unknown")
    del config["thinking_budget"]
    with pytest.raises(ValueError, match="Unknown Pi reasoning"):
        validate_config(config)


def test_budget_requires_explicit_request_mapping():
    config = configuration()
    del config["model_compat"]["thinkingTokenBudgetField"]
    with pytest.raises(ValueError, match="budget mapping"):
        validate_config(config)


@pytest.mark.parametrize(
    "field",
    [
        "max_tokens",
        "max_completion_tokens",
        "model",
        "messages",
        "temperature",
        "stream",
        "tools",
        "bad.field",
        None,
    ],
)
def test_budget_mapping_cannot_override_request_control_fields(field):
    config = configuration()
    config["model_compat"]["thinkingTokenBudgetField"] = field
    with pytest.raises(ValueError, match="non-conflicting"):
        validate_config(config)


@pytest.mark.parametrize("variable", ["thinking.level", "unknown", [], {}, None])
def test_invalid_template_variable_is_rejected(variable):
    config = configuration()
    config["model_compat"]["chatTemplateKwargs"]["enable_thinking"] = {"$var": variable}
    with pytest.raises(ValueError, match="variable"):
        validate_config(config)


@pytest.mark.parametrize("field", ["model_compat", "thinking_budget", "thinking_level_map"])
def test_other_harness_rejects_pi_only_fields(field):
    config = {
        "image": "sha256:" + "1" * 64,
        "model": "fixture",
        "api_base": "http://localhost:1",
        field: configuration()[field],
    }
    with pytest.raises(ValueError, match="supported only by Pi"):
        validate_config(config, harness="deepseek_harness")


@pytest.mark.parametrize("level", ["low", "medium", "xhigh"])
@pytest.mark.parametrize("bounded_bash", [False, True])
def test_bridge_merges_settings_without_changing_config(tmp_path, monkeypatch, level, bounded_bash):
    if bounded_bash and not (Path("/usr/bin/timeout").is_file() and Path("/bin/bash").is_file()):
        pytest.skip("bounded bash requires GNU timeout and bash")
    config = configuration(
        reasoning=level,
        presence_penalty=0.2,
        **({"bash_timeout": 30} if bounded_bash else {}),
    )
    validate_config(config)
    before = copy.deepcopy(config)
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".pi/agent"
    home.mkdir(parents=True)
    existing = {
        "compaction": {"enabled": True, "reserveTokens": 20000},
        "thinkingBudgets": {"minimal": 256},
        "custom": {"retained": True},
    }
    (home / "settings.json").write_text(json.dumps(existing))

    def native(command, **kwargs):
        if command[-1] == "--version":
            return SimpleNamespace(stdout="0.85.1\n")
        model = json.loads((home / "models.json").read_text())["providers"]["diana"]["models"][0]
        assert model["compat"] == config["model_compat"]
        assert model["thinkingLevelMap"] == config["thinking_level_map"]
        assert model["maxTokens"] == 81920
        assert model["samplingParams"] == {"presence_penalty": 0.2}
        settings = json.loads((home / "settings.json").read_text())
        assert settings["compaction"] == existing["compaction"]
        assert settings["custom"] == existing["custom"]
        assert settings["thinkingBudgets"] == {
            "minimal": 256,
            "high" if level == "xhigh" else level: 32768,
        }
        if bounded_bash:
            assert Path(settings["shellPath"]).is_file()
        assert command[command.index("--thinking") + 1] == level
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "4"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    assert bridge.pi_run({"config": config, "problem": "2+2"})["answer"] == "4"
    assert config == before


@pytest.mark.parametrize("timeout", [0.0001, 120, 3600])
@pytest.mark.parametrize("existing_idle", [None, 500])
def test_pi_transport_respects_existing_settings_or_task_timeout(
    tmp_path, monkeypatch, timeout, existing_idle
):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".pi/agent"
    home.mkdir(parents=True)
    if existing_idle is not None:
        (home / "settings.json").write_text(json.dumps({"httpIdleTimeoutMs": existing_idle}))

    def native(command, **kwargs):
        if command[-1] == "--version":
            return SimpleNamespace(stdout="0.85.1\n")
        settings = json.loads((home / "settings.json").read_text())
        expected = existing_idle if existing_idle is not None else max(1, int(timeout * 1000))
        assert settings["httpIdleTimeoutMs"] == expected
        assert 0 <= kwargs["timeout"] <= timeout
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "4"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    assert (
        bridge.pi_run({"config": configuration(timeout=timeout), "problem": "fixture"})["answer"]
        == "4"
    )


@pytest.mark.parametrize("settings", [[], {"thinkingBudgets": []}])
def test_malformed_existing_settings_fail_before_launch(tmp_path, monkeypatch, settings):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".pi/agent"
    home.mkdir(parents=True)
    (home / "settings.json").write_text(json.dumps(settings))
    monkeypatch.setattr(
        bridge.subprocess,
        "run",
        lambda *a, **kw: pytest.fail("launched with invalid settings"),
    )
    with pytest.raises(ValueError, match="must contain an object"):
        bridge.pi_run({"config": configuration(), "problem": "fixture"})


@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Requires Linux and ALPHADIANA_PI_BIN pointing to an installed Pi executable",
)
@pytest.mark.parametrize("level", ["off", "low", "medium", "xhigh"])
def test_real_pi_request_preserves_effort_and_separate_budget(tmp_path, monkeypatch, level):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.pi.agent import PiAgent
    from scripts.validation.native_model_fixture import model_server

    monkeypatch.setenv("HOME", str(tmp_path))
    config = configuration(reasoning=level)
    if level == "off":
        del config["thinking_budget"]
    with model_server() as (url, requests):
        config.update(
            api_base=url.replace("host.containers.internal", "127.0.0.1"),
            pi_bin=os.environ["ALPHADIANA_PI_BIN"],
            runtime="process",
            process_root=str(tmp_path),
            timeout=30,
        )
        del config["image"]
        tmp_path.chmod(0o700)
        validate_config(config)
        agent = PiAgent()
        agent.setup(config)
        try:
            result = agent.solve(
                BenchmarkTask("fixture", "Run the shell tool and report the result.", None)
            )
        finally:
            agent.teardown()
    assert result.answer == "0"
    assert len(requests) == 2
    for request in requests:
        kwargs = request["chat_template_kwargs"]
        assert kwargs["enable_thinking"] is (level != "off")
        assert kwargs["preserve_thinking"] is True
        assert request.get("max_completion_tokens", request.get("max_tokens")) == 81920
        assert request.get("reasoning_effort") is None
        if level == "off":
            assert "reasoning_effort" not in kwargs
            assert "thinking_token_budget" not in request
        else:
            assert kwargs["reasoning_effort"] == level
            assert request["thinking_token_budget"] == 32768


@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Requires Linux and ALPHADIANA_PI_BIN pointing to an installed Pi executable",
)
@pytest.mark.parametrize("limit", [1, 2, 20])
def test_real_pi_combines_thinking_controls_with_runtime_budget(tmp_path, monkeypatch, limit):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.pi.agent import PiAgent
    from scripts.validation.native_model_fixture import model_server

    monkeypatch.setenv("HOME", str(tmp_path))
    tmp_path.chmod(0o700)
    config = configuration(thinking_budget=8192, max_turns=limit)
    del config["image"]
    config.update(
        pi_bin=os.environ["ALPHADIANA_PI_BIN"],
        runtime="process",
        process_root=str(tmp_path),
        timeout=30,
    )
    with model_server() as (url, requests):
        config["api_base"] = url.replace("host.containers.internal", "127.0.0.1")
        agent = PiAgent()
        agent.setup(config)
        try:
            result = agent.solve(
                BenchmarkTask("fixture", "Run the shell tool and report the result.", None)
            )
        finally:
            agent.teardown()
    assert len(requests) == (1 if limit == 1 else 2)
    assert result.finish_reason == ("length" if limit == 1 else "stop")
    for index, request in enumerate(requests):
        assert request.get("max_completion_tokens", request.get("max_tokens")) == 81920
        assert request["thinking_token_budget"] == 8192
        assert request["chat_template_kwargs"]["reasoning_effort"] == "medium"
        assert request["chat_template_kwargs"]["enable_thinking"] is True
        messages = json.dumps(request["messages"])
        assert messages.count("[Diana runtime budget]") == 1
        assert f"Remaining assistant turns: {limit - index} " in messages
        assert "Remaining task time:" in messages
