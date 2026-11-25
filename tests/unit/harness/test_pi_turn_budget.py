"""Budget prompts use the actual generated extension; live tests use a fake model."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from alphadiana.harness._native.deploy import bridge
from alphadiana.harness._native.invocation import validate_config

NODE = os.environ.get("ALPHADIANA_NODE_BIN") or shutil.which("node")


def probe_extension(tmp_path, monkeypatch, script, *, config=None, deadline=None):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(bridge.time, "time", lambda: 1000)
    run = subprocess.run

    def native(command, **kwargs):
        assert command[-2] == "--extension"
        extension = Path(command[-1])
        run(
            [
                NODE,
                "--input-type=module",
                "-e",
                f"""import assert from 'node:assert/strict';
import register from {json.dumps(extension.as_uri())};
const handlers = new Map();
let aborted = 0;
let now = 1000000;
Date.now = () => now;
let activeTools = ['bash'];
register({{
  on: (name, handler) => handlers.set(name, handler),
  setActiveTools: (names) => {{ activeTools = names; }},
}});
const end = (reason) => handlers.get('turn_end')(
  {{message: {{stopReason: reason}}}}, {{abort: () => aborted++}}
);
{script}
""",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "fixture"}],
                        "stopReason": "stop",
                    },
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    request = {
        "config": {
            "model": "fixture",
            "api_base": "http://localhost:1/v1",
            "max_turns": 20,
            "timeout": 120,
            **(config or {}),
        },
        "problem": "fixture",
    }
    if deadline is not None:
        request["deadline_unix_ms"] = deadline
    result = bridge.pi_run(request)
    assert not list((tmp_path / ".pi/agent").glob("turn-budget-*"))
    return result


@pytest.mark.skipif(not NODE, reason="Node is required to execute the Pi extension")
def test_remaining_turns_and_time_refresh_without_mutating_history(tmp_path, monkeypatch):
    result = probe_extension(
        tmp_path,
        monkeypatch,
        r"""
const messages = [{role: 'user', content: 'Original task', timestamp: 1}];
const original = JSON.stringify(messages);
const prompt = () => handlers.get('context')({messages}).messages;
let context = prompt();
assert.equal(context.length, 2);
assert.match(context.at(-1).content, /Remaining assistant turns: 20 \(including this response\)/);
assert.match(context.at(-1).content, /Remaining task time: 120 seconds/);
assert.equal(context.at(-1).role, 'user');
end('toolUse');
now += 31000;
context = prompt();
assert.equal(context.length, 2);
assert.match(context.at(-1).content, /Remaining assistant turns: 19 /);
assert.match(context.at(-1).content, /Remaining task time: 89 seconds/);
for (let turn = 1; turn < 19; turn++) end('toolUse');
context = prompt();
assert.match(context.at(-1).content, /Remaining assistant turns: 1 /);
assert.match(context.at(-1).content, /last turn: do not call tools/);
now += 100000;
assert.match(prompt().at(-1).content, /Remaining task time: 0 seconds/);
end('stop');
assert.equal(aborted, 0);
assert.equal(JSON.stringify(messages), original);
""",
    )
    assert result["finish_reason"] == "stop"
    assert "turn_budget" not in result["response_json"]


@pytest.mark.skipif(not NODE, reason="Node is required to execute the Pi extension")
def test_twentieth_tool_turn_keeps_existing_hard_abort(tmp_path, monkeypatch):
    result = probe_extension(
        tmp_path,
        monkeypatch,
        """
for (let turn = 0; turn < 19; turn++) end('toolUse');
assert.equal(aborted, 0);
end('toolUse');
assert.equal(aborted, 1);
const last = handlers.get('context')({messages: []}).messages.at(-1);
assert.match(last.content, /Remaining assistant turns: 0 /);
""",
    )
    assert result["finish_reason"] == "length"
    assert result["response_json"]["turn_budget"] == {
        "max_turns": 20,
        "completed_turns": 20,
        "termination_reason": "max_turns",
    }


@pytest.mark.skipif(not NODE, reason="Node is required to execute the Pi extension")
def test_task_startup_is_charged_to_remaining_time(tmp_path, monkeypatch):
    probe_extension(
        tmp_path,
        monkeypatch,
        """
const prompt = handlers.get('context')({messages: []}).messages.at(-1);
assert.match(prompt.content, /Remaining task time: 75 seconds/);
""",
        deadline=1075000,
    )


@pytest.mark.skipif(not NODE, reason="Node is required to execute the Pi extension")
@pytest.mark.parametrize("use_full_tool_budget", [False, True])
def test_tool_budget_denies_calls_and_keeps_final_reply(
    tmp_path, monkeypatch, use_full_tool_budget
):
    result = probe_extension(
        tmp_path,
        monkeypatch,
        f"""
const call = handlers.get('tool_call');
const prompt = () => handlers.get('context')({{messages: []}}).messages.at(-1).content;
const full = {json.dumps(use_full_tool_budget)};
const allowed = full ? 16 : 1;
for (let i = 0; i < allowed; i++) assert.equal(call(), undefined);
assert.match(prompt(), new RegExp('Remaining tool calls: ' + (16 - allowed)));
if (full) {{
  // Both extra requests are in the same assistant turn as the admitted calls.
  assert.equal(call().block, true);
  assert.equal(call().block, true);
  end('toolUse');
}} else {{
  end('toolUse');
  assert.deepEqual(activeTools, ['bash']);
  end('toolUse');
  assert.equal(call().block, true);
  assert.equal(call().block, true);
}}
assert.deepEqual(activeTools, []);
end('stop');
assert.equal(aborted, 0);
""",
        config={"max_turns": 3, "max_tool_calls": 16},
    )
    assert result["finish_reason"] == "stop"
    assert result["response_json"]["tool_budget"] == {
        "max_tool_calls": 16,
        "admitted": 16 if use_full_tool_budget else 1,
        "denied": 2,
    }


@pytest.mark.skipif(not NODE, reason="Node is required to execute the Pi extension")
@pytest.mark.parametrize("training", [{}, {"enabled": True}, {"enabled": False}, None])
def test_training_preserves_capture_context_and_hard_cap(
    tmp_path, monkeypatch, training
):
    enabled = training is not None and training.get("enabled", True)
    result = probe_extension(
        tmp_path,
        monkeypatch,
        f"""
assert.equal(handlers.has('context'), {json.dumps(not enabled)});
for (let turn = 0; turn < 20; turn++) end('toolUse');
assert.equal(aborted, 1);
""",
        config={"training": training},
    )
    assert result["finish_reason"] == "length"


def test_without_turn_limit_does_not_install_budget_extension(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    def native(command, **kwargs):
        assert "--extension" not in command
        return SimpleNamespace(
            stderr="",
            stdout=json.dumps(
                {
                    "type": "message_end",
                    "message": {"role": "assistant", "content": [], "stopReason": "stop"},
                }
            ),
        )

    monkeypatch.setattr(bridge.subprocess, "run", native)
    assert (
        bridge.pi_run(
            {
                "config": {"model": "fixture", "api_base": "http://localhost:1/v1"},
                "problem": "fixture",
            }
        )["finish_reason"]
        == "stop"
    )


@pytest.mark.parametrize("limit", [True, 0, -1, 1.5, "20"])
def test_invalid_turn_limit_fails_before_execution(limit):
    with pytest.raises(ValueError, match="max_turns"):
        validate_config(
            {
                "image": "sha256:" + "a" * 64,
                "model": "fixture",
                "api_base": "http://localhost:1/v1",
                "max_turns": limit,
            }
        )


@pytest.mark.skipif(
    not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Set ALPHADIANA_PI_BIN to an installed Pi executable",
)
@pytest.mark.parametrize("limit", [1, 2, 20])
def test_installed_pi_receives_budget_without_extra_model_calls(tmp_path, monkeypatch, limit):
    from scripts.validation.native_model_fixture import model_server

    monkeypatch.setenv("HOME", str(tmp_path))
    with model_server() as (url, requests):
        result = bridge.pi_run(
            {
                "config": {
                    "pi_bin": os.environ["ALPHADIANA_PI_BIN"],
                    "model": "fixture",
                    "api_base": url.replace("host.containers.internal", "127.0.0.1"),
                    "timeout": 30,
                    "max_turns": limit,
                },
                "problem": "Run the shell tool and report the result.",
                "work_dir": str(tmp_path),
            }
        )
    assert len(requests) == (1 if limit == 1 else 2)
    for index, request in enumerate(requests):
        content = json.dumps(request["messages"])
        assert content.count("[Diana runtime budget]") == 1
        assert f"Remaining assistant turns: {limit - index} " in content
        assert "Remaining task time:" in content
    assert result["finish_reason"] == ("length" if limit == 1 else "stop")
