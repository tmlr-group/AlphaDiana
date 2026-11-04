"""Training settings prevent extra Pi compaction calls outside native capture."""

import copy
import json
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from alphadiana.harness._internal.capture_records import (
    ModelIdentity,
    PolicyIdentity,
    SamplingPlan,
)
from alphadiana.harness._internal.deploy import bridge
from alphadiana.harness._internal.native_configuration import validate_config


def configuration():
    digest = "a" * 64
    plan = SamplingPlan(
        "round",
        PolicyIdentity(digest, digest, digest),
        ("task",),
        2,
        8,
        1.0,
        1,
        ModelIdentity("fixture", "revision", digest, digest),
        "publication",
        "grpo",
    )
    return {
        "image": "sha256:" + digest,
        "model": "fixture",
        "api_base": "http://localhost:1/v1",
        "timeout": 45,
        "max_tokens": 8,
        "max_turns": 2,
        "training": {"sampling_plan": asdict(plan), "max_calls": 2},
    }


def completion():
    return SimpleNamespace(
        stderr="",
        stdout=json.dumps(
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "answer"}],
                    "stopReason": "stop",
                },
            }
        ),
    )


@pytest.mark.parametrize("explicit_enabled", [False, True])
@pytest.mark.parametrize("context_window", [None, 16384])
@pytest.mark.parametrize("inherited_compaction", [False, True])
def test_training_disables_compaction_before_pi_launch(
    tmp_path, monkeypatch, explicit_enabled, context_window, inherited_compaction
):
    monkeypatch.setenv("HOME", str(tmp_path))
    config = configuration()
    if explicit_enabled:
        config["training"]["enabled"] = True
    if context_window is not None:
        config["context_window"] = context_window
    validate_config(config)
    original = copy.deepcopy(config)
    home = tmp_path / ".pi" / "agent"
    home.mkdir(parents=True)
    inherited = {"custom": {"retained": True}}
    if inherited_compaction:
        inherited["compaction"] = {
            "enabled": True,
            "reserveTokens": 16384,
            "keepRecentTokens": 0,
        }
    (home / "settings.json").write_text(json.dumps(inherited))
    launched = []

    def native(*args, **kwargs):
        settings = json.loads((home / "settings.json").read_text())
        assert settings["compaction"]["enabled"] is False
        assert settings["custom"] == inherited["custom"]
        if inherited_compaction:
            assert settings["compaction"]["reserveTokens"] == 16384
            assert settings["compaction"]["keepRecentTokens"] == 0
        model = json.loads((home / "models.json").read_text())["providers"]["diana"][
            "models"
        ][0]
        assert model["contextWindow"] == (context_window or 128000)
        assert model["maxTokens"] == 8
        assert kwargs["timeout"] == 45
        launched.append(True)
        return completion()

    monkeypatch.setattr(bridge.subprocess, "run", native)
    assert bridge.pi_run({"config": config, "problem": "fixture"})["answer"] == "answer"
    assert launched == [True]
    assert config == original


@pytest.mark.parametrize("training", [None, {"enabled": False}])
def test_nontraining_preserves_inherited_compaction(tmp_path, monkeypatch, training):
    monkeypatch.setenv("HOME", str(tmp_path))
    config = configuration()
    config.update(training=training, context_window=16384)
    validate_config(config)
    home = tmp_path / ".pi" / "agent"
    home.mkdir(parents=True)
    compaction = {"enabled": True, "reserveTokens": 20000, "keepRecentTokens": 100}
    (home / "settings.json").write_text(json.dumps({"compaction": compaction}))

    def native(*args, **kwargs):
        assert (
            json.loads((home / "settings.json").read_text())["compaction"] == compaction
        )
        return completion()

    monkeypatch.setattr(bridge.subprocess, "run", native)
    assert bridge.pi_run({"config": config, "problem": "fixture"})["answer"] == "answer"


def test_training_refuses_malformed_compaction_before_pi_launch(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".pi" / "agent"
    home.mkdir(parents=True)
    (home / "settings.json").write_text(json.dumps({"compaction": []}))
    monkeypatch.setattr(
        bridge.subprocess,
        "run",
        lambda *a, **kw: pytest.fail("launched with invalid settings"),
    )
    with pytest.raises(ValueError, match="settings.compaction must contain an object"):
        bridge.pi_run({"config": configuration(), "problem": "fixture"})
