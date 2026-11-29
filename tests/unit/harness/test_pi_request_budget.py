"""Request limits must include provider calls, not just completed tool turns."""

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from alphadiana.harness._native.configuration import validate_config
from alphadiana.harness._native.deploy import bridge


def test_explicit_model_call_budget_is_validated():
    cfg = {
        "image": "sha256:" + "a" * 64,
        "model": "m",
        "api_base": "http://example.invalid/v1",
        "max_model_calls": 2,
    }
    validate_config(cfg)
    with pytest.raises(ValueError):
        validate_config({**cfg, "max_model_calls": 0})
    with pytest.raises(ValueError):
        validate_config(cfg, harness="deepseek_harness")


@pytest.mark.skipif(shutil.which("node") is None, reason="Requires host Node.js")
def test_budget_extension_aborts_before_extra_provider_request(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    original_run = subprocess.run

    def run(command, **kwargs):
        extensions = [
            command[i + 1] for i, x in enumerate(command) if x == "--extension"
        ]
        assert extensions
        # Execute generated JS with the Pi hook contract; no fake source-text check.
        js = """const hooks={}; let aborted=false;
const {default: install}=await import(process.argv[1]);
install({on:(name,fn)=>{hooks[name]=fn}});
const ctx={abort:()=>{aborted=true}};
let sent=0;
for(let i=0;i<4;i++) { await hooks.before_provider_request({},ctx); if(aborted) break; sent++; }
if(sent!==2) throw Error('sent '+sent+' requests');
"""
        result = original_run(
            ["node", "--input-type=module", "-e", js, extensions[-1]],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        settings = json.loads((tmp_path / ".pi/agent/settings.json").read_text())
        assert settings["retry"]["enabled"] is False
        assert settings["retry"]["provider"]["maxRetries"] == 0
        assert settings["compaction"]["enabled"] is False
        message = {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "stopReason": "stop",
                "content": [{"type": "text", "text": "done"}],
            },
        }
        return SimpleNamespace(stdout=json.dumps(message) + "\n", stderr="")

    monkeypatch.setattr(bridge.subprocess, "run", run)
    response = bridge.pi_run(
        {
            "config": {
                "model": "m",
                "api_base": "http://example.invalid/v1",
                "max_model_calls": 2,
            },
            "problem": "p",
            "work_dir": str(tmp_path),
        }
    )
    assert response["response_json"]["model_call_budget"]["started_calls"] == 2
    assert response["response_json"]["model_call_budget"]["exhausted"] is True
    assert response["finish_reason"] == "length"


@pytest.mark.skipif(
    not __import__("os").environ.get("ALPHADIANA_NATIVE_IMAGE"),
    reason="Requires real Pi Podman image",
)
def test_real_pi_budget_stops_before_second_http_request():
    import os

    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.pi.agent import PiAgent
    from scripts.validation.native_model_fixture import model_server

    with model_server(shell_command="printf RETAINED > probe.cc") as (
        endpoint,
        requests,
    ):
        agent = PiAgent()
        agent.setup(
            {
                "image": os.environ["ALPHADIANA_NATIVE_IMAGE"],
                "model": "fixture",
                "api_base": endpoint,
                "timeout": 60,
                "max_model_calls": 1,
                "output_files": ["probe.cc"],
                "reasoning": "off",
                "model_compat": {
                    "thinkingFormat": "qwen-chat-template",
                    "supportsDeveloperRole": False,
                },
            }
        )
        try:
            result = agent.solve(BenchmarkTask("budget", "Run the shell tool", None))
            assert len(requests) == 1
            assert result.finish_reason == "length"
            assert result.workspace_file_contents["probe.cc"] == "RETAINED"
            assert result.response_json["model_call_budget"]["started_calls"] == 1
        finally:
            agent.teardown()


@pytest.mark.parametrize(
    "receipt",
    [
        None,
        {},
        {"max_model_calls": 2, "started_calls": 3, "exhausted": True},
        {"max_model_calls": 2, "started_calls": True, "exhausted": False},
        {"max_model_calls": 2, "started_calls": 1, "exhausted": True},
        {"max_model_calls": 9, "started_calls": 1, "exhausted": False},
    ],
)
def test_enabled_budget_requires_matching_execution_receipt(
    tmp_path, monkeypatch, receipt
):
    from tests.unit.harness.test_pi_training_compaction import completion

    monkeypatch.setenv("HOME", str(tmp_path))

    def run(*args, **kwargs):
        if receipt is not None:
            extension = next((tmp_path / ".pi/agent").glob("model-calls-*.mjs"))
            extension.with_suffix(".json").write_text(json.dumps(receipt))
        return completion()

    monkeypatch.setattr(bridge.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="model budget extension"):
        bridge.pi_run(
            {
                "config": {
                    "model": "fixture",
                    "api_base": "http://localhost/v1",
                    "max_model_calls": 2,
                },
                "problem": "test",
            }
        )
    assert not list((tmp_path / ".pi/agent").glob("model-calls-*"))


@pytest.mark.parametrize("inherited", [False, True])
def test_omitted_request_budget_preserves_compaction_and_retry(
    tmp_path, monkeypatch, inherited
):
    from copy import deepcopy

    from tests.unit.harness.test_pi_training_compaction import completion

    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / ".pi/agent"
    home.mkdir(parents=True)
    original = {
        "compaction": {
            "enabled": True,
            "reserveTokens": 8192,
            "keepRecentTokens": 2048,
        },
        "retry": {"enabled": True, "maxRetries": 3, "provider": {"maxRetries": 1}},
    }
    if inherited:
        (home / "settings.json").write_text(json.dumps(original))
    config = {
        "model": "fixture",
        "api_base": "http://localhost/v1",
        "context_window": 32768,
    }
    before = deepcopy(config)

    def run(command, **kwargs):
        assert not any("model-calls-" in part for part in command)
        return completion()

    monkeypatch.setattr(bridge.subprocess, "run", run)
    result = bridge.pi_run({"config": config, "problem": "test"})
    settings = json.loads((home / "settings.json").read_text())
    assert config == before
    assert "model_call_budget" not in result["response_json"]
    assert "turn_budget" not in result["response_json"]
    assert result["finish_reason"] == "stop"
    if inherited:
        assert settings["compaction"] == original["compaction"]
        assert settings["retry"] == original["retry"]
    else:
        assert settings["compaction"] == bridge.pi_compaction_settings(32768)
        assert "retry" not in settings


@pytest.mark.skipif(
    not __import__("os").environ.get("ALPHADIANA_PI_BIN"),
    reason="Requires ALPHADIANA_PI_BIN for real Pi with a deterministic HTTP fixture",
)
@pytest.mark.parametrize("cap, tool_cap", [(None, None), (1, None), (2, None), (2, 1)])
def test_real_pi_bridge_opt_in_and_default_behavior(
    tmp_path, monkeypatch, capsys, cap, tool_cap
):
    import io
    import os

    from alphadiana.testing.native_model_fixture import model_server

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with model_server(shell_command="printf RETAINED > result.txt") as (
        endpoint,
        requests,
    ):
        config = {
            "model": "fixture",
            "api_base": endpoint.replace("host.containers.internal", "127.0.0.1"),
            "api_key": "keyless",
            "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
            "timeout": 30,
            "reasoning": "off",
            "model_compat": {
                "thinkingFormat": "qwen-chat-template",
                "supportsDeveloperRole": False,
            },
        }
        if cap is not None:
            config.update(max_model_calls=cap, output_files=["result.txt"])
        if tool_cap is not None:
            config.update(max_tool_calls=tool_cap, max_turns=3)
        request = {
            "harness": "pi",
            "config": config,
            "problem": "Run the shell task.",
            "work_dir": str(tmp_path),
            "input_dir": str(tmp_path / "input"),
        }
        monkeypatch.setattr(bridge.sys, "stdin", io.StringIO(json.dumps(request)))
        bridge.main()
        result = json.loads(capsys.readouterr().out)
        assert len(requests) == (1 if cap == 1 else 2)
        assert result["finish_reason"] == ("length" if cap == 1 else "stop")
        if cap is None:
            assert "model_call_budget" not in result["response_json"]
            assert "workspace_file_contents" not in result
        else:
            assert result["workspace_file_contents"] == {"result.txt": "RETAINED"}
            assert result["response_json"]["model_call_budget"]["started_calls"] == len(
                requests
            )
        if tool_cap:
            assert result["response_json"]["tool_budget"]["admitted"] == 1
