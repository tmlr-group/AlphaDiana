"""Constructed fixtures verify settings delivered to the installed Pi CLI."""

import json
import os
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


@pytest.mark.parametrize("penalty", [None, 0.0, 1.5])
@pytest.mark.parametrize(
    "window, output", [(24576, 4096), (65536, 32000), (114688, 81920), (131072, 81920)]
)
def test_pi_preserves_native_compaction_budget(
    tmp_path, monkeypatch, penalty, window, output
):
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = []

    def native(*args, **kwargs):
        home = tmp_path / ".pi" / "agent"
        model = json.loads((home / "models.json").read_text())["providers"]["diana"][
            "models"
        ][0]
        settings = json.loads((home / "settings.json").read_text())["compaction"]
        assert model["contextWindow"] == window
        assert model["maxTokens"] == output
        if penalty is None:
            assert "samplingParams" not in model
        else:
            assert model["samplingParams"] == {"presence_penalty": penalty}
        assert settings == {
            "enabled": True,
            "reserveTokens": 16384,
            "keepRecentTokens": min(20000, (window - 16384) // 2),
        }
        assert (
            settings["keepRecentTokens"] + settings["reserveTokens"]
            < model["contextWindow"]
        )
        seen.append(True)
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    settings = config(
        context_window=window,
        max_tokens=output,
        **({} if penalty is None else {"presence_penalty": penalty}),
    )
    validate_config(settings)
    result = bridge.pi_run({"config": settings, "problem": "fixture"})
    assert seen and result["answer"] == "ok"


@pytest.mark.parametrize("window", [True, "65536", 0, -1])
def test_invalid_context_window_fails_before_launch(window):
    with pytest.raises(ValueError, match="context_window"):
        validate_config(config(context_window=window))


@pytest.mark.parametrize("window, recent", [(4096, 0), (32000, 7808), (36096, 9856)])
def test_small_context_windows_preserve_native_compaction_policy(window, recent):
    validate_config(config(context_window=window))
    assert bridge.pi_compaction_settings(window) == {
        "enabled": True,
        "reserveTokens": 16384,
        "keepRecentTokens": recent,
    }


def test_deepseek_default_route_rejects_context_window():
    from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent

    with pytest.raises(ValueError, match="context_window requires the openai-completions route"):
        DeepSeekHarnessAgent().setup(config())


@pytest.mark.parametrize("penalty", [True, "1.5", -3, 3, float("nan"), float("inf")])
def test_invalid_presence_penalty_fails_before_launch(penalty):
    with pytest.raises(ValueError, match="presence_penalty"):
        validate_config(config(presence_penalty=penalty))


def test_sampling_params_reach_the_official_sdk_field(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = []

    def native(*args, **kwargs):
        home = tmp_path / ".pi" / "agent"
        model = json.loads((home / "models.json").read_text())["providers"]["diana"]["models"][0]
        assert model["samplingParams"] == {"presence_penalty": 0.2, "temperature": 0}
        seen.append(True)
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    settings = config(presence_penalty=0.2, sampling_params={"temperature": 0})
    validate_config(settings)
    validate_config(config(sampling_params={"temperature": 0, "top_p": 1, "top_k": 20}))
    result = bridge.pi_run({"config": settings, "problem": "fixture"})
    assert seen and result["answer"] == "ok"


@pytest.mark.parametrize(
    "params",
    [{}, {"temperature": True}, {"temperature": -0.1}, {"top_p": 1.1}, {"top_k": 0}, {"tools": []}],
)
def test_invalid_sampling_params_fail_before_launch(params):
    with pytest.raises(ValueError, match="sampling_params"):
        validate_config(config(sampling_params=params))


def test_deepseek_rejects_sampling_params():
    from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent

    settings = config(sampling_params={"temperature": 0})
    settings.pop("context_window")
    with pytest.raises(ValueError, match="sampling_params is supported only by Pi"):
        DeepSeekHarnessAgent().setup(settings)


def test_deepseek_rejects_presence_penalty():
    from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent

    settings = config(presence_penalty=1.5)
    settings.pop("context_window")
    with pytest.raises(ValueError, match="presence_penalty is supported only by Pi"):
        DeepSeekHarnessAgent().setup(settings)


def test_sampling_params_cannot_override_training_capture():
    from dataclasses import asdict
    from tests.unit.harness.test_pi_training import plan

    settings = config(
        sampling_params={"temperature": 0},
        training={"sampling_plan": asdict(plan()), "enabled": True},
    )
    with pytest.raises(ValueError, match="native capture owns the sampling policy"):
        validate_config(settings)


@pytest.mark.parametrize("enabled", [None, True, False])
def test_presence_penalty_cannot_be_silently_overridden_by_training(enabled):
    from dataclasses import asdict
    from tests.unit.harness.test_pi_training import plan

    training = {"sampling_plan": asdict(plan())}
    if enabled is not None:
        training["enabled"] = enabled
    settings = config(presence_penalty=1.5, training=training)
    if enabled is False:
        validate_config(settings)
    else:
        with pytest.raises(ValueError, match="presence_penalty cannot be combined"):
            validate_config(settings)


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Set ALPHADIANA_PI_BIN to an installed Pi executable",
)
def test_installed_pi_compacts_with_native_summary_budget(tmp_path, monkeypatch):
    from scripts.validation.native_model_fixture import model_server

    monkeypatch.setenv("HOME", str(tmp_path))
    # Constructed usage forces real Pi's compaction without generating 35k tokens.
    with model_server(prompt_tokens=35000, shell_command="printf '%49000s' X") as (
        url, requests
    ):
        result = bridge.pi_run(
            {
                "config": config(
                    pi_bin=os.environ["ALPHADIANA_PI_BIN"],
                    api_base=url.replace("host.containers.internal", "127.0.0.1"),
                    timeout=30,
                    context_window=40000,
                ),
                "problem": "Read marker using the shell.",
                "work_dir": str(tmp_path),
            }
        )
    summaries = [r for r in requests if not r.get("tools")]
    assert summaries, "Pi did not compact above the configured threshold"
    # Pi sizes summaries from the model's output limit, not from reserveTokens.
    budgets = {r.get("max_tokens", r.get("max_completion_tokens")) for r in summaries}
    assert budgets and all(0 < budget <= 32000 for budget in budgets), budgets
    assert result["answer"] == "0" and result["finish_reason"] == "stop"


@pytest.mark.parametrize(
    "modalities, expected",
    [(None, ["text"]), (["text", "image"], ["text", "image"])],
)
def test_model_entry_declares_the_configured_input_modalities(
    tmp_path, monkeypatch, modalities, expected
):
    monkeypatch.setenv("HOME", str(tmp_path))

    def native(*args, **kwargs):
        home = tmp_path / ".pi" / "agent"
        model = json.loads((home / "models.json").read_text())["providers"]["diana"]["models"][0]
        assert model["input"] == expected
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    settings = config(**({} if modalities is None else {"input_modalities": modalities}))
    validate_config(settings)
    result = bridge.pi_run({"config": settings, "problem": "fixture"})
    # The entry actually used is reported, so callers can refuse a text-only run.
    assert result["response_json"]["model_input"] == expected


@pytest.mark.parametrize("modalities", [["image"], ["text", "text"], ["text", "audio"], "text"])
def test_invalid_input_modalities_fail_before_launch(modalities):
    with pytest.raises(ValueError, match="input_modalities"):
        validate_config(config(input_modalities=modalities))


def test_transient_retry_sets_pis_turn_retry_and_reports_each_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    def native(*args, **kwargs):
        settings = json.loads((tmp_path / ".pi" / "agent" / "settings.json").read_text())
        # 5, 10, 20 s, each capped at 30 s; no hidden SDK-level retries.
        assert settings["retry"] == {
            "enabled": True,
            "maxRetries": 3,
            "baseDelayMs": 5000,
            "maxAgentDelayMs": 30000,
            "provider": {"maxRetries": 0},
        }
        events = [
            {"type": "auto_retry_start", "attempt": 1, "maxAttempts": 3, "delayMs": 5000,
             "errorMessage": "502 Bad Gateway"},
            {"type": "auto_retry_end", "success": True, "attempt": 1},
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "ok"}],
                    "stopReason": "stop",
                },
            },
        ]
        return SimpleNamespace(stderr="", stdout="\n".join(json.dumps(e) for e in events))

    monkeypatch.setattr(bridge.subprocess, "run", native)
    settings = config(transient_retry={"max_retries": 3, "base_delay_s": 5, "max_delay_s": 30})
    validate_config(settings)
    result = bridge.pi_run({"config": settings, "problem": "fixture"})
    retries = result["response_json"]["transient_retries"]
    assert [r["type"] for r in retries] == ["auto_retry_start", "auto_retry_end"]
    assert result["response_json"]["retry_policy"]["baseDelayMs"] == 5000


@pytest.mark.parametrize(
    "retry",
    [
        {"max_retries": 3, "base_delay_s": 5},
        {"max_retries": 11, "base_delay_s": 5, "max_delay_s": 30},
        {"max_retries": 3, "base_delay_s": 0, "max_delay_s": 30},
        {"max_retries": 3, "base_delay_s": 40, "max_delay_s": 30},
    ],
)
def test_invalid_transient_retry_fails_before_launch(retry):
    with pytest.raises(ValueError, match="transient_retry"):
        validate_config(config(transient_retry=retry))


def test_transient_retry_overrides_the_runtime_retry_delays(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = {}

    def native(*args, **kwargs):
        seen.update(json.loads((tmp_path / ".pi" / "agent" / "settings.json").read_text()))
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    monkeypatch.setattr(bridge, "_pi_sdk_root", lambda executable: tmp_path)
    settings = config(
        context_window=131072,
        reasoning="medium",
        transient_retry={"max_retries": 3, "base_delay_s": 5, "max_delay_s": 30},
        runtime_settings={
            "context_window": 131072,
            "output_budget": "remaining_context",
            "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
            "reasoning": "medium",
            "compaction": {"enabled": True, "reserve_tokens": 16384, "keep_recent_tokens": 20000},
            "transient_retries": 3,
        },
    )
    settings.pop("max_tokens")
    validate_config(settings)
    bridge.pi_run({"config": settings, "problem": "fixture"})
    assert seen["retry"]["baseDelayMs"] == 5000 and seen["retry"]["maxRetries"] == 3
    assert seen["compaction"] == {"enabled": True, "reserveTokens": 16384, "keepRecentTokens": 20000}
    with pytest.raises(ValueError, match="transient_retry"):
        validate_config({**settings, "transient_retry": {**settings["transient_retry"], "max_retries": 2}})


def test_bridge_failure_diagnostic_carries_a_redacted_message(tmp_path, monkeypatch):
    import io
    import subprocess
    import sys

    request = {
        "harness": "pi",
        "problem": "fixture",
        "config": {**config(), "api_key": "sk-request-secret-123"},
    }
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(request)))

    def fail(_request):
        raise ValueError("Cannot reach model with key sk-request-secret-123 at /opt/pi")

    monkeypatch.setattr(bridge, "pi_run", fail)
    monkeypatch.setattr(bridge, "_SECRETS", [])
    with pytest.raises(ValueError) as caught:
        bridge.main()  # main records this request's credentials before failing
    message = bridge._diagnostic_message(caught.value)
    assert message == "Cannot reach model with key <redacted> at /opt/pi"
    # The script's own guard prints that message in its final diagnostic line.
    result = subprocess.run(
        [sys.executable, bridge.__file__],
        input=json.dumps({"harness": "pi", "problem": "x", "config": {"api_key": "sk-abcdefgh12345"}}),
        capture_output=True,
        text=True,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        timeout=60,
    )
    diagnostic = json.loads(result.stderr.strip().splitlines()[-1])
    assert result.returncode == 1 and diagnostic["stage"] == "initialization"
    assert diagnostic["message"] and "sk-abcdefgh12345" not in diagnostic["message"]


_EXHAUSTED_STDERR = (
    'DIANA_RUNTIME_CONTEXT_EXHAUSTED {"prompt_tokens": 131500, "context_window": 131072}\n'
    "DIANA_RUNTIME_FAILURE context_exhausted\n"
)


@pytest.mark.parametrize(
    "enabled, stderr, expected",
    [
        (True, _EXHAUSTED_STDERR, "exhausted the context window after compaction"),
        (False, _EXHAUSTED_STDERR, "tokenizer preparation failed"),
        (True, "DIANA_RUNTIME_FAILURE context_exhausted\n", "tokenizer preparation failed"),
        (True, "DIANA_RUNTIME_FAILURE tokenize\n", "tokenizer preparation failed"),
    ],
)
def test_context_exhaustion_after_compaction_is_its_own_stop(
    tmp_path, monkeypatch, enabled, stderr, expected
):
    """Only a counted overflow with compaction enabled is the method's stop."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        bridge.subprocess, "run", lambda *a, **k: SimpleNamespace(stderr=stderr, stdout="")
    )
    monkeypatch.setattr(bridge, "_pi_sdk_root", lambda executable: tmp_path)
    compaction = {"enabled": enabled, "reserve_tokens": 16384, "keep_recent_tokens": 20000}
    settings = config(
        context_window=131072,
        reasoning="medium",
        runtime_settings={
            "context_window": 131072,
            "output_budget": "remaining_context",
            "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
            "reasoning": "medium",
            "compaction": compaction,
            "transient_retries": 3,
        },
    )
    settings.pop("max_tokens")
    with pytest.raises(RuntimeError, match=expected) as caught:
        bridge.pi_run({"config": settings, "problem": "fixture"})
    exhausted = isinstance(caught.value, bridge.PiContextExhausted)
    assert exhausted is (expected.startswith("exhausted"))
    assert bridge.PHASE == ("context_exhausted" if exhausted else "tokenize")
    if exhausted:
        assert caught.value.context_exhaustion == {
            "prompt_tokens": 131500,
            "context_window": 131072,
            "compaction": compaction,
        }
