"""Reject unsupported Pi budget mappings before any generation occurs."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from alphadiana.harness._native.deploy import bridge


def installed_pi(tmp_path, version, exit_code=0):
    executable = tmp_path / "pi"
    queried = tmp_path / "version-queried"
    generated = tmp_path / "generation-started"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        "if '--version' in sys.argv:\n"
        f"    Path({str(queried)!r}).touch()\n"
        f"    print({version!r})\n"
        f"    raise SystemExit({exit_code})\n"
        f"Path({str(generated)!r}).touch()\n"
        "print(json.dumps({'type': 'message_end', 'message': {"
        "'role': 'assistant', 'content': [{'type': 'text', 'text': '4'}], "
        "'stopReason': 'stop'}}))\n"
    )
    executable.chmod(0o700)
    return executable, queried, generated


def request(executable):
    return {
        "config": {
            "pi_bin": str(executable),
            "model": "fixture",
            "api_base": "http://127.0.0.1:1/v1",
            "reasoning": "medium",
            "thinking_budget": 32768,
            "max_tokens": 81920,
            "model_compat": {"thinkingTokenBudgetField": "thinking_token_budget"},
        },
        "problem": "2+2",
    }


@pytest.mark.parametrize(
    "version", ["0.84.2", "0.85.0", "0.85.1-beta.1", "unknown", ""]
)
def test_incompatible_pi_fails_before_generation(tmp_path, monkeypatch, version):
    executable, queried, generated = installed_pi(tmp_path, version)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(
        ValueError, match="thinking_budget requires Pi >= 0.85.1"
    ) as error:
        bridge.pi_run(request(executable))
    assert str(executable) in str(error.value)
    assert repr(version) in str(error.value)
    assert "install a compatible Pi or omit thinking_budget" in str(error.value)
    assert queried.exists()
    assert not generated.exists()
    assert not (tmp_path / ".pi/agent/models.json").exists()
    assert not (tmp_path / ".pi/agent/settings.json").exists()


@pytest.mark.parametrize("version", ["0.85.1", "0.85.2", "0.85.1+vendor.1", "1.0.0"])
def test_supported_pi_preserves_configured_budget(tmp_path, monkeypatch, version):
    executable, queried, generated = installed_pi(tmp_path, version)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert bridge.pi_run(request(executable))["answer"] == "4"
    assert queried.exists() and generated.exists()
    settings = json.loads((tmp_path / ".pi/agent/settings.json").read_text())
    assert settings["thinkingBudgets"]["medium"] == 32768


def test_unbudgeted_pi_keeps_existing_startup(tmp_path, monkeypatch):
    executable, queried, generated = installed_pi(tmp_path, "0.84.2")
    monkeypatch.setenv("HOME", str(tmp_path))
    data = request(executable)
    del data["config"]["thinking_budget"]
    assert bridge.pi_run(data)["answer"] == "4"
    assert generated.exists() and not queried.exists()


def test_failed_version_query_does_not_start_generation(tmp_path, monkeypatch):
    executable, queried, generated = installed_pi(tmp_path, "0.85.1", exit_code=2)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match="Cannot verify Pi version"):
        bridge.pi_run(request(executable))
    assert queried.exists() and not generated.exists()


def test_missing_executable_has_actionable_error(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match="Cannot verify Pi version") as error:
        bridge.pi_run(request(tmp_path / "missing-pi"))
    assert "thinking_budget requires Pi >= 0.85.1" in str(error.value)


@pytest.mark.parametrize("timeout, expected", [(None, 10), (120, 10), (0.25, 0.25)])
def test_version_query_is_bounded_and_timeout_is_explicit(
    monkeypatch, timeout, expected
):
    def run(command, **kwargs):
        assert command == ["fixture-pi", "--version"]
        assert kwargs["timeout"] == expected
        raise subprocess.TimeoutExpired(command, expected)

    monkeypatch.setattr(bridge.subprocess, "run", run)
    with pytest.raises(ValueError, match="Cannot verify Pi version"):
        bridge._check_pi_thinking_budget_runtime("fixture-pi", timeout)


def test_version_query_consumes_existing_task_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    ticks = iter([100, 103])
    monkeypatch.setattr(bridge.time, "monotonic", lambda: next(ticks))
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[-1] == "--version":
            assert kwargs["timeout"] == 10
            return SimpleNamespace(stdout="0.85.1\n")
        assert kwargs["timeout"] == 17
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

    monkeypatch.setattr(bridge.subprocess, "run", run)
    data = request(tmp_path / "pi")
    data["config"]["timeout"] = 20
    assert bridge.pi_run(data)["answer"] == "4"
    assert len(calls) == 2


@pytest.mark.skipif(
    sys.platform not in {"linux", "darwin"},
    reason="Native process mode requires qualified POSIX process ownership",
)
@pytest.mark.parametrize("version", ["0.84.2", "private-diagnostic-token"])
def test_native_error_exposes_only_safe_budget_guidance(tmp_path, version):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness._native.invocation import NativeHarnessError
    from alphadiana.harness.pi.agent import PiAgent

    executable, queried, generated = installed_pi(tmp_path, version)
    config = request(executable)["config"]
    config.update(
        runtime="process", process_root=str(tmp_path), api_key="private-api-key"
    )
    tmp_path.chmod(0o700)
    agent = PiAgent()
    agent.setup(config)
    try:
        with pytest.raises(
            NativeHarnessError, match="thinking_budget requires Pi >= 0.85.1"
        ) as error:
            agent.solve(BenchmarkTask("fixture", "2+2", None))
        message = str(error.value)
        assert "install a compatible Pi or omit thinking_budget" in message
        assert (
            "Pi 0.84.2" in message
            if version == "0.84.2"
            else "Unverified Pi version" in message
        )
        assert "private-diagnostic-token" not in message
        assert "private-api-key" not in message
        assert error.value.error_type == "native_harness_initialization"
        assert queried.exists() and not generated.exists()
    finally:
        agent.teardown()
