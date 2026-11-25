"""Exercise real stdio MCP, host endpoint, Pi extension and native solve binding."""

import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.harness.base import AgentResponse
from alphadiana.harness.pi.agent import PiAgent
from alphadiana.harness.pi.tool_session import TaskToolSession, ToolSessionError

FIXTURE = Path(__file__).parents[2] / "fixtures" / "mcp_task_server.py"
NODE = os.environ.get("ALPHADIANA_NODE_BIN") or shutil.which("node")


@pytest.fixture
def settings(tmp_path):
    pytest.importorskip("mcp")
    pytest.importorskip("jsonschema")
    return {
        "server": {
            "command": sys.executable,
            "args": [str(FIXTURE)],
            "env": {
                "FIXTURE_LOG": str(tmp_path / "calls.jsonl"),
                "FIXTURE_PID": str(tmp_path / "pid"),
            },
        },
        "tool_ids": ["echo", "fail", "slow", "crash", "large"],
        "startup_timeout_s": 10,
        "call_timeout_s": 2,
        "max_calls": 6,
    }


def session(settings, names=None, **kwargs):
    return TaskToolSession(
        settings, task_id="task-1", tool_ids=names or ["echo"], **kwargs
    )


def test_real_mcp_result_receipt_replay_and_owned_cleanup(settings, tmp_path):
    with session(settings) as owner:
        client = owner.stage(tmp_path)
        first = owner.call("call-1", "echo", {"text": "original"})
        assert first["result"]["structuredContent"] == {"echo": "original"}
        assert (
            owner.call("call-1", "echo", {"text": "original"})["result"]
            == first["result"]
        )
        assert (
            owner.call("call-1", "echo", {"text": "changed"})["error"]
            == "call_identity_changed"
        )
        receipt = owner.receipt()
        assert receipt["actual_calls"] == receipt["successful_calls"] == 1
        assert receipt["replayed_calls"] == 1
        assert receipt["catalog"][0]["inputSchema"]["required"] == ["text"]
    assert owner.receipt()["status"] == "closed"
    assert not owner._worker.is_alive()
    assert Path(settings["server"]["env"]["FIXTURE_PID"] + ".closed").exists()
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(client["endpoint"] + "/tools", timeout=1)
    assert len((tmp_path / "calls.jsonl").read_text().splitlines()) == 1


def test_grants_schema_budget_and_tool_errors(settings):
    settings["max_calls"] = 4
    with session(settings, ["echo", "fail"]) as owner:
        assert owner.call("a", "slow", {"text": "x"})["error"] == "tool_not_granted"
        assert owner.call("b", "echo", {"text": 1})["error"] == "invalid_arguments"
        result = owner.call("c", "fail", {"text": "failure"})
        assert result["result"]["isError"] is True
        assert owner.call("d", "echo", {"text": "ok"})["remaining_calls"] == 0
        assert (
            owner.call("e", "echo", {"text": "over"})["error"]
            == "tool_budget_exhausted"
        )
    receipt = owner.receipt()
    assert receipt["actual_calls"] == 2
    assert receipt["failed_calls"] == receipt["successful_calls"] == 1
    owner.raise_if_failed()


def test_rejected_attempts_do_not_read_files_but_dispatch_and_replay_do(
    settings, monkeypatch
):
    with session(settings) as owner:
        checked = []
        original = owner._check_files

        def check():
            checked.append(True)
            original()

        monkeypatch.setattr(owner, "_check_files", check)
        assert (
            owner.call("denied", "slow", {"text": "x"})["error"] == "tool_not_granted"
        )
        assert (
            owner.call("invalid", "echo", {"text": 1})["error"] == "invalid_arguments"
        )
        assert checked == []
        assert owner.call("valid", "echo", {"text": "ok"})["error"] is None
        assert checked == [True]
        assert (
            owner.call("valid", "echo", {"text": "changed"})["error"]
            == "call_identity_changed"
        )
        assert checked == [True]
        assert owner.call("valid", "echo", {"text": "ok"})["error"] is None
        assert checked == [True, True]
    assert checked == [True, True, True]  # Final shutdown check remains mandatory.


@pytest.mark.parametrize("names", [None, [], ["unknown"], ["echo", "echo"]])
def test_task_requires_explicit_nonempty_subset(settings, names):
    with pytest.raises(ValueError, match="grants"):
        TaskToolSession(settings, task_id="task", tool_ids=names)


def test_catalog_missing_task_tool_fails_before_pi(settings):
    settings["tool_ids"].append("missing")
    with pytest.raises(ToolSessionError) as failure:
        with session(settings, ["missing"]):
            pytest.fail("must not start Pi")
    assert (
        failure.value.partial_response.metadata["mcp_tool_session"]["status"]
        == "failed"
    )


@pytest.mark.parametrize("thread_name", ["diana-mcp-client", "diana-mcp-endpoint"])
def test_worker_start_failure_keeps_a_typed_failure_receipt(
    settings, monkeypatch, thread_name
):
    owner = session(settings)
    start = threading.Thread.start

    def fail(thread):
        if thread.name == thread_name:
            raise RuntimeError("could not start thread")
        return start(thread)

    monkeypatch.setattr(threading.Thread, "start", fail)
    with pytest.raises(ToolSessionError) as failure:
        with owner:
            pytest.fail("MCP startup should have failed")
    receipt = failure.value.partial_response.metadata["mcp_tool_session"]
    assert (receipt["status"], receipt["failure"]) == ("failed", "startup_failure")
    if owner._http is not None:
        assert owner._http.socket.fileno() == -1
    assert not owner._worker.is_alive()


@pytest.mark.parametrize("name", ["slow", "crash"])
def test_unknown_outcome_is_fatal_never_retried(settings, name):
    settings["call_timeout_s"] = 0.15
    with session(settings, [name]) as owner:
        assert (
            owner.call("a", name, {"text": "x"})["error"]
            == "mcp_call_failed_or_timed_out"
        )
        assert (
            owner.call("a", name, {"text": "x"})["error"] == "tool_session_unavailable"
        )
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed()
    assert owner.receipt()["actual_calls"] == 1
    assert not owner._worker.is_alive()


def test_result_size_limit_fails_session(settings):
    settings["max_result_bytes"] = 1000
    with session(settings, ["large"]) as owner:
        assert (
            owner.call("a", "large", {"text": "large"})["error"]
            == "tool_result_exceeds_budget"
        )
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed()


def test_file_fingerprint_option_has_a_value_binding_migration_error(settings):
    settings["files"] = [{"path": "/provider.json", "sha256": "a" * 64}]
    with pytest.raises(ValueError, match="replace sha256 with an independent"):
        session(settings)


@pytest.mark.parametrize("when", ["startup", "call", "replay", "shutdown"])
def test_actual_bound_json_values_detect_configuration_drift(settings, tmp_path, when):
    path = tmp_path / "provider.json"
    expected = {"effects": {"A": 0.9}, "candidates": ["A", "B"]}
    path.write_text(json.dumps(expected))
    expected_path = tmp_path / "expected.json"
    expected_path.write_text(json.dumps(expected))
    settings["files"] = [{"path": str(path), "expected_path": str(expected_path)}]
    owner = session(settings)
    # Equivalent JSON formatting and object order do not change the binding.
    path.write_text('{"candidates":["A","B"],"effects":{"A":0.9}}\n')
    if when == "startup":
        path.write_text('{"effects":{"A":0.2},"candidates":["A","B"]}')
        with pytest.raises(ToolSessionError):
            owner.__enter__()
        assert owner._worker is None
    else:
        with owner:
            assert owner.call("original", "echo", {"text": "ok"})["error"] is None
            path.write_text('{"effects":{"A":0.2},"candidates":["A","B"]}')
            if when != "shutdown":
                call_id = "original" if when == "replay" else "next"
                assert (
                    owner.call(call_id, "echo", {"text": "ok"})["error"]
                    == "invalid_or_changed_input"
                )
    assert owner.receipt()["failure"] == "bound_input_changed"
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed()


@pytest.mark.parametrize("when", ["before_config", "after_config"])
def test_bio_fixture_generated_configuration_uses_actual_value_binding(tmp_path, when):
    from alphadiana.harness._native.configuration import validate_config
    from alphadiana.testing.bio_pi_fixture import agent_config, create_fixture

    pytest.importorskip("alphaapollo.domains.bio.tools.mcp")
    fixture = create_fixture(tmp_path / "bio")
    path = Path(fixture["provider"]["path"])
    original = json.loads(path.read_text())
    changed = {**original, "effects": {**original["effects"], "GENE_A": 0.2}}
    if when == "before_config":
        path.write_text(json.dumps(changed))
    config = agent_config(
        fixture,
        pi_bin=sys.executable,
        process_root=tmp_path / "process",
        api_base="http://localhost:1/v1",
        model="fixture",
    )
    validate_config(config)
    owner = TaskToolSession(
        config["tool_session"], task_id="bio", tool_ids=fixture["grants"]
    )
    if when == "after_config":
        owner._check_files()
        path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="configuration changed"):
        owner._check_files()


def test_replay_distinguishes_signed_zero(settings):
    settings["tool_ids"].append("json_echo")
    with session(settings, ["json_echo"]) as owner:
        first = owner.call("zero", "json_echo", {"payload": -0.0})
        assert first["result"]["content"][0]["text"] == "-0.0"
        assert (
            owner.call("zero", "json_echo", {"payload": 0.0})["error"]
            == "call_identity_changed"
        )
        assert owner.receipt()["actual_calls"] == 1


def test_replay_compares_the_json_tree_sent_by_direct_clients(settings):
    settings["tool_ids"].append("json_echo")
    with session(settings, ["json_echo"]) as owner:
        result = owner.call("tuple", "json_echo", {"payload": (True,)})
        assert result["result"]["content"][0]["text"] == "[true]"
        assert (
            owner.call("tuple", "json_echo", {"payload": [True]})["result"]
            == result["result"]
        )
        assert (
            owner.call("tuple", "json_echo", {"payload": (1,)})["error"]
            == "call_identity_changed"
        )
        assert owner.receipt()["actual_calls"] == 1


@pytest.mark.parametrize(
    "replacement,changed",
    [
        ('{"value":0.90000000000000001}', True),
        ('{"value":NaN,"value":0.9}', True),
        ('{"value":Infinity}', True),
        ('{"value":0.9,"value":0.9}', True),
        ('{"value":0.90}', False),
    ],
)
def test_bound_json_preserves_decimal_values_and_rejects_invalid_tokens(
    settings, tmp_path, replacement, changed
):
    path, expected = tmp_path / "provider.json", tmp_path / "expected.json"
    path.write_text('{"value":0.9}')
    expected.write_text('{"value":0.9}')
    settings["files"] = [{"path": str(path), "expected_path": str(expected)}]
    with session(settings) as owner:
        assert owner.call("first", "echo", {"text": "ok"})["error"] is None
        path.write_text(replacement)
        result = owner.call("second", "echo", {"text": "ok"})
        assert result["error"] == ("invalid_or_changed_input" if changed else None)
    assert owner.receipt()["status"] == ("failed" if changed else "closed")
    assert owner._replies == {} and owner._bound_values is None
    assert owner._bound_bytes == {}


@pytest.mark.parametrize("partial", [False, True])
def test_runner_refuses_bound_file_score_reuse_after_both_files_change(
    tmp_path, monkeypatch, partial
):
    import copy

    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.runner import Runner

    path, expected = tmp_path / "provider.json", tmp_path / "expected.json"
    for file in (path, expected):
        file.write_text('{"effects":{"A":0.9}}')
    config = ExperimentConfig(
        agent_name="pi",
        agent_version="fixture",
        agent_config={
            "model": "fixture",
            "api_base": "http://localhost:1/v1",
            "tool_session": {
                "server": {"command": sys.executable},
                "tool_ids": ["echo"],
                "files": [{"path": str(path), "expected_path": str(expected)}],
            },
        },
        benchmark_name="custom",
        benchmark_config={
            "problems": [
                {"id": f"t{i}", "problem": "1+1?", "answer": "2"} for i in range(3)
            ]
        },
        scorer_name="numeric",
        run_id="bound-files",
        output_dir=str(tmp_path / "results"),
        max_concurrent=1,
        task_retries=0,
    )
    calls, cancel = [], threading.Event()

    def setup(self, values):
        self.config = copy.deepcopy(values)

    def solve(self, task, sandbox=None):
        calls.append(task.task_id)
        if partial and len(calls) == 1:
            cancel.set()
        return AgentResponse(answer="2")

    monkeypatch.setattr(PiAgent, "setup", setup)
    monkeypatch.setattr(PiAgent, "solve", solve)
    monkeypatch.setattr(PiAgent, "teardown", lambda self: None)

    def run(event=None):
        owner = Runner(config, cancel_event=event)
        try:
            owner.setup()
            return owner.run()
        finally:
            owner.teardown()

    assert run(cancel).valid_scored == (1 if partial else 3)
    original_calls = len(calls)
    for file in (path, expected):
        file.write_text('{"effects":{"A":0.2}}')
    with pytest.raises(ValueError, match="mutable references.*saved results"):
        run()
    assert len(calls) == original_calls
    config.run_id = "new-approved-input"
    assert run().valid_scored == 3
    assert len(calls) == original_calls + 3


@pytest.mark.parametrize("stage", ["call", "shutdown"])
def test_unparseable_configuration_drift_finalizes_failure_and_clears_values(
    settings, tmp_path, stage
):
    path, expected = tmp_path / "provider.json", tmp_path / "expected.json"
    path.write_text('{"value": "private configuration canary"}')
    expected.write_bytes(path.read_bytes())
    settings["files"] = [{"path": str(path), "expected_path": str(expected)}]
    assert "private configuration canary" not in json.dumps(settings)
    with session(settings) as owner:
        assert owner.call("one", "echo", {"text": "ok"})["error"] is None
        path.write_text("[" * 2000 + "0" + "]" * 2000)
        if stage == "call":
            assert (
                owner.call("two", "echo", {"text": "ok"})["error"]
                == "invalid_or_changed_input"
            )
            path.write_bytes(expected.read_bytes())
            assert (
                owner.call("three", "echo", {"text": "ok"})["error"]
                == "tool_session_unavailable"
            )
    assert owner.receipt()["status"] == "failed"
    assert owner.receipt()["failure"] == "bound_input_changed"
    assert owner._replies == {} and owner._bound_values is None
    assert owner._bound_bytes == {}
    assert "private configuration canary" not in json.dumps(owner.receipt())


def test_expected_configuration_requires_a_separate_file(settings, tmp_path):
    path = tmp_path / "provider.json"
    path.write_text("{}")
    settings["files"] = [{"path": str(path), "expected_path": str(path)}]
    with pytest.raises(ToolSessionError) as failure, session(settings):
        pytest.fail("same file cannot establish an independent expectation")
    assert (
        failure.value.partial_response.metadata["mcp_tool_session"]["failure"]
        == "bound_input_changed"
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_each_binding_checks_its_own_approval_for_a_shared_path(
    settings, tmp_path, reverse
):
    path, good, bad = (
        tmp_path / name for name in ("provider.json", "good.json", "bad.json")
    )
    path.write_text('{"effect":0.9}')
    good.write_text('{"effect":0.9}')
    bad.write_text('{"effect":0.2}')
    refs = [good, bad] if not reverse else [bad, good]
    settings["files"] = [{"path": str(path), "expected_path": str(p)} for p in refs]
    owner = session(settings)
    with pytest.raises(ToolSessionError), owner:
        pytest.fail("conflicting approvals must fail before provider startup")
    assert owner._worker is None
    assert owner.receipt()["failure"] == "bound_input_changed"
    assert owner._bound_bytes == {}


@pytest.mark.parametrize("actual,changed", [("0", True), ("-0", False), ("-0.0", True)])
@pytest.mark.parametrize("stage", ["startup", "call"])
def test_bound_integer_zero_retains_its_sign_and_token_kind(
    settings, tmp_path, actual, changed, stage
):
    path, expected = tmp_path / "provider.json", tmp_path / "expected.json"
    expected.write_text('{"value":-0}')
    path.write_text('{"value":' + (actual if stage == "startup" else "-0") + "}")
    settings["files"] = [{"path": str(path), "expected_path": str(expected)}]
    owner = session(settings)
    if stage == "startup" and changed:
        with pytest.raises(ToolSessionError), owner:
            pytest.fail("integer zero must retain its sign and token kind")
        assert owner._worker is None
    else:
        with owner:
            assert owner.call("first", "echo", {"text": "ok"})["error"] is None
            path.write_text('{"value":' + actual + "}")
            assert owner.call("second", "echo", {"text": "ok"})["error"] == (
                "invalid_or_changed_input" if changed else None
            )
    assert owner.receipt()["status"] == ("failed" if changed else "closed")
    assert owner._bound_values is None and owner._bound_bytes == {}


def test_ready_cannot_bypass_request_budget(settings, tmp_path):
    settings["max_request_bytes"] = 1024
    with session(settings) as owner:
        client = owner.stage(tmp_path)
        request = urllib.request.Request(
            client["endpoint"] + "/ready",
            data=b" " * 1025,
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with pytest.raises(urllib.error.HTTPError) as failure:
            urllib.request.urlopen(request)
        assert failure.value.code == 400
        assert owner.receipt()["client_ready"] is False
    assert owner.receipt()["failure"] == "registration_exceeds_request_budget"
    assert owner.receipt()["registration_request_bytes"] == 1025


def test_replay_compares_nested_values_and_types_not_fingerprints(settings):
    settings["tool_ids"].append("json_echo")
    with session(settings, ["json_echo"]) as owner:
        arguments = {"payload": {"a": [True, None, 1, 1.0], "b": "value"}}
        first = owner.call("original", "json_echo", arguments)
        arguments["payload"]["a"][0] = False
        same = {"payload": {"b": "value", "a": [True, None, 1, 1.0]}}
        assert owner.call("original", "json_echo", same)["result"] == first["result"]
        changed = {"payload": {"b": "value", "a": [1, None, 1, 1.0]}}
        assert (
            owner.call("original", "json_echo", changed)["error"]
            == "call_identity_changed"
        )
        changed["payload"]["a"] = [True, None, 1.0, 1.0]
        assert (
            owner.call("original", "json_echo", changed)["error"]
            == "call_identity_changed"
        )
        changed["payload"]["a"] = [True, None, 2, 1.0]
        assert (
            owner.call("original", "json_echo", changed)["error"]
            == "call_identity_changed"
        )
        assert owner.call("original", "echo", same)["error"] == "call_identity_changed"
    assert owner.receipt()["actual_calls"] == 1
    assert owner.receipt()["replayed_calls"] == 1
    assert owner._replies == {}
    owner.raise_if_failed()


def test_http_auth_and_pi_registration_handshake(settings, tmp_path):
    with session(settings) as owner:
        client = owner.stage(tmp_path)
        with pytest.raises(urllib.error.HTTPError) as failure:
            urllib.request.urlopen(client["endpoint"] + "/tools")
        assert failure.value.code == 401
        request = urllib.request.Request(
            client["endpoint"] + "/ready",
            data=json.dumps(
                {
                    "tool_ids": ["echo"],
                    "tools": owner._catalog,
                }
            ).encode(),
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with urllib.request.urlopen(request) as response:
            assert response.status == 200
    owner.raise_if_failed(require_ready=True)


@pytest.mark.parametrize("change", ["name", "schema", "schema_type", "legacy_field"])
def test_registration_rejects_changed_catalog_contents(settings, tmp_path, change):
    import copy

    with session(settings) as owner:
        client = owner.stage(tmp_path)
        tools = copy.deepcopy(owner._catalog)
        if change == "name":
            tools[0]["name"] = "different"
        elif change == "schema":
            tools[0]["inputSchema"]["required"] = []
        elif change == "schema_type":
            tools[0]["inputSchema"]["additionalProperties"] = 0
        body = {"tool_ids": ["echo"], "tools": tools}
        if change == "legacy_field":
            body["catalog_sha256"] = "removed fingerprint field"
        request = urllib.request.Request(
            client["endpoint"] + "/ready",
            data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with pytest.raises(urllib.error.HTTPError) as failure:
            urllib.request.urlopen(request)
        assert failure.value.code == 400
        assert owner.receipt()["client_ready"] is False
        assert owner.receipt()["actual_calls"] == 0
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed(require_ready=True)


def test_registration_accepts_actual_catalog_with_different_object_key_order(
    settings, tmp_path
):
    def reorder(value):
        if isinstance(value, dict):
            return {key: reorder(value[key]) for key in reversed(value)}
        if isinstance(value, list):
            return [reorder(item) for item in value]
        return value

    with session(settings) as owner:
        client = owner.stage(tmp_path)
        request = urllib.request.Request(
            client["endpoint"] + "/ready",
            data=json.dumps(
                {"tools": reorder(owner._catalog), "tool_ids": ["echo"]}
            ).encode(),
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with urllib.request.urlopen(request) as response:
            assert response.status == 200
    owner.raise_if_failed(require_ready=True)
    assert owner.receipt()["schema"] == "alphadiana.mcp-tool-session.v2"
    assert not (
        {
            "catalog_sha256",
            "server_identity",
            "input_digests",
            "client_extension_sha256",
        }
        & owner.receipt().keys()
    )


@pytest.mark.skipif(not NODE, reason="Node is required to run the actual extension")
@pytest.mark.parametrize(
    "schema_number,changed,request_budget",
    [
        (None, False, None),
        (None, True, None),
        (1000000000000000128, False, None),
        (1000000000000000129, False, None),
        (None, False, 390),
        (None, False, 389),
    ],
)
def test_extension_forwards_effective_catalog_arguments_and_errors(
    settings, tmp_path, schema_number, changed, request_budget
):
    if schema_number is not None:
        settings["server"]["env"]["FIXTURE_SCHEMA_NUMBER"] = str(schema_number)
    if request_budget is not None:
        settings["max_request_bytes"] = request_budget
    mismatch = changed or schema_number == 1000000000000000129 or request_budget == 389
    with session(settings, ["echo", "fail"]) as owner:
        client = owner.stage(tmp_path)
        result = subprocess.run(
            [
                NODE,
                "--input-type=module",
                "-e",
                f"""
import assert from 'node:assert/strict';
import register from {json.dumps(Path(client["extension_path"]).as_uri())};
const tools = new Map(), handlers = new Map(); let active = [];
await register({{registerTool: t => tools.set(t.name, t),
  setActiveTools: names => active = names, getActiveTools: () => active,
  getAllTools: () => [...tools.values()].map(t => ({{ ...t,
    parameters: {str(changed).lower()} ? {{type: 'object'}} : t.parameters }})),
  on: (name, handler) => handlers.set(name, handler)}});
if ({str(mismatch).lower()}) {{
  await assert.rejects(handlers.get('session_start')(), /HTTP 400/);
  process.exit(0);
}}
await handlers.get('session_start')();
assert.deepEqual(active, ['echo', 'fail']);
const result = await tools.get('echo').execute('pi-id', {{text: 'through Pi'}});
assert.equal(result.content[0].text, 'through Pi');
assert.deepEqual(result.details.mcpStructuredContent, {{echo: 'through Pi'}});
const error = await tools.get('fail').execute('pi-error', {{text: 'error'}});
assert.deepEqual(handlers.get('tool_result')({{details: error.details}}), {{isError: true}});
""",
            ],
            env={**os.environ, "DIANA_MCP_TOOL_SESSION": json.dumps(client)},
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr
    if mismatch:
        with pytest.raises(ToolSessionError):
            owner.raise_if_failed(require_ready=True)
        assert owner.receipt()["actual_calls"] == 0
    else:
        owner.raise_if_failed(require_ready=True)
        assert owner.receipt()["actual_calls"] == 2
    if request_budget is not None:
        assert owner.receipt()["registration_request_bytes"] == 390


@pytest.mark.skipif(not NODE, reason="Node is required to run the actual extension")
def test_extension_keeps_listed_native_tools_and_windows_old_images(settings, tmp_path):
    settings.update(native_tools=["bash"], image_history_messages=1)
    with session(settings, ["echo", "fail"]) as owner:
        client = owner.stage(tmp_path)
        assert client["native_tools"] == ["bash"]
        result = subprocess.run(
            [
                NODE,
                "--input-type=module",
                "-e",
                f"""
import assert from 'node:assert/strict';
import register from {json.dumps(Path(client["extension_path"]).as_uri())};
const tools = new Map(), handlers = new Map(); let active = [];
await register({{registerTool: t => tools.set(t.name, t),
  setActiveTools: names => active = names, getActiveTools: () => active,
  getAllTools: () => [...tools.values()],
  on: (name, handler) => handlers.set(name, handler)}});
await handlers.get('session_start')();
assert.deepEqual(active, ['echo', 'fail', 'bash']);
const image = {{type: 'image', data: 'AAAA', mimeType: 'image/png'}};
const out = handlers.get('context')({{messages: [
  {{role: 'user', content: [{{type: 'text', text: 'task'}}, image]}},
  {{role: 'assistant', content: [{{type: 'text', text: 'look'}}]}},
  {{role: 'toolResult', content: [image]}},
]}});
assert.deepEqual(out.messages[0].content[1], {{type: 'text', text: '[earlier image omitted]'}});
assert.deepEqual(out.messages[2].content[0], image);
""",
            ],
            env={**os.environ, "DIANA_MCP_TOOL_SESSION": json.dumps(client)},
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not NODE, reason="Node is required to run the actual extension")
def test_extension_nudges_a_turn_without_a_tool_call_until_the_limit(settings, tmp_path):
    settings.update(continue_nudges=2)
    with session(settings, ["echo", "fail"]) as owner:
        client = owner.stage(tmp_path)
        assert client["continue_nudges"] == 2
        result = subprocess.run(
            [
                NODE,
                "--input-type=module",
                "-e",
                f"""
import assert from 'node:assert/strict';
import register from {json.dumps(Path(client["extension_path"]).as_uri())};
const tools = new Map(), handlers = new Map(); let active = []; const sent = [];
await register({{registerTool: t => tools.set(t.name, t),
  setActiveTools: names => active = names, getActiveTools: () => active,
  getAllTools: () => [...tools.values()],
  sendUserMessage: (text, options) => sent.push([text, options]),
  on: (name, handler) => handlers.set(name, handler)}});
await handlers.get('session_start')();
const end = stopReason => handlers.get('agent_end')({{messages: [
  {{role: 'user', content: 'task'}},
  {{role: 'assistant', content: [{{type: 'thinking', thinking: 'hm'}}], stopReason}}]}});
await end('stop');                     // reasoning only, no tool call: nudge 1
await end('stop');                     // nudge 2 (consecutive limit)
await end('stop');                     // limit reached: the run may end
assert.equal(sent.length, 2);
assert.equal(sent[0][1].deliverAs, 'followUp');
assert.match(sent[0][0], /call finish when the task is done/);
await tools.get('echo').execute('pi-1', {{text: 'act'}});   // a tool call resets the count
await end('stop');
assert.equal(sent.length, 3);
await end('aborted');                  // aborts and errors are never nudged
assert.equal(sent.length, 3);
""",
            ],
            env={**os.environ, "DIANA_MCP_TOOL_SESSION": json.dumps(client)},
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr
        nudges = owner.receipt()["continue_nudges"]
        assert [n["consecutive"] for n in nudges] == [1, 2, 1]
        assert [n["after_calls"] for n in nudges] == [0, 0, 1]
        assert owner.record_nudge({"consecutive": 3, "after_calls": 1})[0] == 400


@pytest.mark.skipif(not NODE, reason="Node is required to run the actual extension")
def test_extension_never_nudges_after_the_episode_ended(settings, tmp_path):
    settings.update(continue_nudges=5)
    with session(settings, ["echo", "fail"]) as owner:
        client = owner.stage(tmp_path)
        result = subprocess.run(
            [
                NODE,
                "--input-type=module",
                "-e",
                f"""
import assert from 'node:assert/strict';
import register from {json.dumps(Path(client["extension_path"]).as_uri())};
const tools = new Map(), handlers = new Map(); let active = []; const sent = [];
await register({{registerTool: t => tools.set(t.name, t),
  setActiveTools: names => active = names, getActiveTools: () => active,
  getAllTools: () => [...tools.values()],
  sendUserMessage: text => sent.push(text),
  on: (name, handler) => handlers.set(name, handler)}});
await handlers.get('session_start')();
// The served episode reports its end in the tool result payload.
await tools.get('echo').execute('pi-1', {{text: JSON.stringify({{environment_terminated: true}})}});
await handlers.get('agent_end')({{messages: [{{role: 'assistant', content: [], stopReason: 'stop'}}]}});
assert.equal(sent.length, 0);
""",
            ],
            env={**os.environ, "DIANA_MCP_TOOL_SESSION": json.dumps(client)},
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr
        assert owner.receipt().get("continue_nudges", []) == []


@pytest.mark.parametrize("nudges", [-1, 21, True, 1.5])
def test_invalid_continue_nudges_are_refused(nudges):
    from alphadiana.harness.pi.tool_session import validate_tool_session

    with pytest.raises(ValueError, match="continue_nudges"):
        validate_tool_session(
            {
                "server": {"command": sys.executable},
                "tool_ids": ["echo"],
                "continue_nudges": nudges,
            }
        )


@pytest.mark.parametrize(
    "credential_name", ["API_KEY", "GITHUB_TOKEN", "provider_token"]
)
def test_native_solve_binds_grants_and_preserves_sanitized_final_receipt(
    settings,
    monkeypatch,
    credential_name,
    tmp_path,
):
    from alphadiana.harness._native.invocation import NativePodmanAgent

    secret = "provider-key-must-not-persist"
    settings["server"]["env"][credential_name] = secret
    agent = PiAgent()
    agent.config = {"tool_session": settings, "runtime": "process", "timeout": 15}

    def solve(self, task, *, tool_session, started):
        assert set(tool_session.tool_ids) == {"echo"}
        tool_session._receipt["client_ready"] = True
        tool_session.call("a", "echo", {"text": secret})
        return AgentResponse(answer="done " + secret)

    monkeypatch.setattr(NativePodmanAgent, "_solve", solve)
    result = agent.solve(
        SimpleNamespace(task_id="task", metadata={"mcp_tool_grants": ["echo"]})
    )
    assert secret not in json.dumps(asdict(result))
    assert result.metadata["mcp_tool_session"]["status"] == "closed"
    assert result.metadata["mcp_tool_session"]["actual_calls"] == 1

    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.results.store import ResultStore
    from alphadiana.scorer.numeric import NumericScorer

    task = BenchmarkTask("task", "fixture", "2")
    store = ResultStore(str(tmp_path / "results"), "mcp-redaction")
    store.append(task, result, NumericScorer().score(task, result))
    for path in (tmp_path / "results").rglob("*"):
        if path.is_file():
            assert secret.encode() not in path.read_bytes()


def test_forwarded_schema_and_scientific_fields_survive_receipt_redaction(
    settings, tmp_path
):
    settings["tool_ids"] = ["schema_echo"]
    with session(settings, ["schema_echo"]) as owner:
        client = owner.stage(tmp_path)
        request = urllib.request.Request(
            client["endpoint"] + "/tools",
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with urllib.request.urlopen(request) as response:
            catalog = json.load(response)["tools"]
        assert catalog[0]["inputSchema"]["properties"]["api_key"] == {"type": "string"}
        result = owner.call("a", "schema_echo", {"api_key": "public-scientific-value"})[
            "result"
        ]
        assert result["structuredContent"] == {
            "secret_measurement": "public-scientific-value"
        }
    assert owner.receipt()["catalog_redacted"] is True
    assert owner.receipt()["calls"][0]["result_redacted"] is True


def test_missing_registration_acknowledgement_is_explicit_failure(settings):
    with session(settings) as owner:
        pass
    with pytest.raises(ToolSessionError) as failure:
        owner.raise_if_failed(require_ready=True)
    receipt = failure.value.partial_response.metadata["mcp_tool_session"]
    assert receipt["status"] == "failed"
    assert receipt["failure"] == "pi_tool_registration_missing"


def test_provider_disappearing_without_a_tool_call_cannot_complete(settings, tmp_path):
    import signal
    import time

    with session(settings) as owner:
        os.kill(int((tmp_path / "pid").read_text()), signal.SIGTERM)
        time.sleep(0.05)
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed()
    assert owner.receipt()["actual_calls"] == 0


def test_close_waits_for_inflight_call_and_freezes_receipt(settings, tmp_path):
    import threading
    import time

    settings["call_timeout_s"] = 3
    with session(settings, ["slow"]) as owner:
        worker = threading.Thread(
            target=lambda: owner.call("a", "slow", {"text": "pending"})
        )
        worker.start()
        until = time.monotonic() + 2
        while not (tmp_path / "calls.jsonl").exists() and time.monotonic() < until:
            time.sleep(0.01)
        assert (tmp_path / "calls.jsonl").exists()
    worker.join(timeout=4)
    assert not worker.is_alive()
    receipt = owner.receipt()
    time.sleep(0.05)
    assert receipt == owner.receipt()
    assert receipt["status"] == "failed"


@pytest.mark.parametrize(
    "field,value", [("candidate_entry", "extension.ts"), ("training", {})]
)
def test_configuration_rejects_competing_tool_authorities(settings, field, value):
    from alphadiana.harness._native.configuration import validate_config

    config = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture",
        "api_base": "http://localhost:1/v1",
        "tool_session": settings,
        field: value,
    }
    with pytest.raises(ValueError):
        validate_config(config)


@pytest.mark.parametrize("credential_name", ["TOKEN", "GITHUB_TOKEN", "provider_token"])
@pytest.mark.parametrize(
    "credential_before", ["", "provider-before-rotation", "redacted", "model-a"]
)
def test_pi_identity_ignores_credentials_but_binds_model_and_tool_budget(
    credential_name,
    credential_before,
):
    pytest.importorskip("alphadiana.harness.pi.tool_session")
    from alphadiana.harness.pi.agent import PiAgent

    settings = {
        "model": "model-a",
        "api_key": "credential-before-rotation",
        "process_root": "/owned/first",
        "tool_session": {
            "max_calls": 1,
            "server": {"env": {credential_name: credential_before}},
        },
    }
    identity = PiAgent.configuration_identity(settings, environment_credentials=True)
    rotated = {
        **settings,
        "api_key": "credential-after-rotation",
        "process_root": "/owned/second",
        "tool_session": {
            "max_calls": 1,
            "server": {"env": {credential_name: "provider-after-rotation"}},
        },
    }
    assert (
        PiAgent.configuration_identity(rotated, environment_credentials=True)
        == identity
    )
    assert (
        PiAgent.configuration_identity(
            {**rotated, "model": "model-b"}, environment_credentials=True
        )
        != identity
    )
    assert (
        PiAgent.configuration_identity(
            {**rotated, "tool_session": {**rotated["tool_session"], "max_calls": 2}},
            environment_credentials=True,
        )
        != identity
    )


def test_pi_identity_retains_actual_redacted_settings_instead_of_a_fingerprint():
    config = {
        "model": "model-a",
        "api_key": "credential-before-rotation",
        "process_root": "/owned/first",
        "tool_session": {
            "max_calls": 1,
            "server": {"env": {"GITHUB_TOKEN": "provider-before-rotation"}},
        },
    }
    agent = PiAgent()
    agent.config = config
    identity = agent.execution_identity()
    assert identity["schema"] == "alphadiana.pi-settings.v2"
    assert identity["settings"]["model"] == "model-a"
    assert identity["settings"]["tool_session"]["max_calls"] == 1
    assert "credential-before-rotation" not in json.dumps(identity)
    assert "provider-before-rotation" not in json.dumps(identity)
    assert agent.campaign_execution_identity() == agent.execution_identity()


def test_structured_pi_identity_does_not_persist_credential_arguments_or_urls():
    config = {
        "model": "model-a",
        "api_base": "https://user:private-password@host/v1?api_key=private-query&route=public",
        "tool_session": {
            "server": {
                "env": {
                    "GITHUB_TOKEN": "private-token",
                    "DATABASE_URL": "postgresql://user:private-db@db/name",
                },
                "args": [
                    "--api-key",
                    "private-argument",
                    "--model",
                    "model-a",
                    "--endpoint=https://user:private-endpoint@host/v1",
                    "endpoint https://user:private-spaced@host/v1 and https://user:private-second@host/v1",
                    "-password",
                    "private-single-dash",
                ],
            }
        },
    }
    identity = PiAgent.configuration_identity(config)
    assert "model-a" in json.dumps(identity) and "route=public" in json.dumps(identity)
    for secret in [
        "private-endpoint",
        "private-spaced",
        "private-second",
        "private-single-dash",
        "private-password",
        "private-query",
        "private-token",
        "private-db",
        "private-argument",
    ]:
        assert secret not in json.dumps(identity)
        assert secret not in json.dumps(
            PiAgent.configuration_identity(config, environment_credentials=True)
        )
    assert config["tool_session"]["server"]["env"]["GITHUB_TOKEN"] == "private-token"


def test_candidate_mcp_composition_requires_isolated_public_scope(settings, tmp_path):
    from alphadiana.harness.native import tree_digest, validate_config

    candidate = tmp_path / "candidate.ts"
    candidate.write_text("export default function (_pi: unknown) {}\n")
    config = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture",
        "api_base": "http://localhost:1/v1",
        "network_isolation": True,
        "max_turns": 18,
        "max_tool_calls": 6,
        "tool_session": settings | {"allow_candidate_extensions": True},
        "candidate_root": str(tmp_path),
        "candidate_entry": candidate.name,
        "candidate_digest": tree_digest(tmp_path),
    }
    validate_config(config)
    with pytest.raises(ValueError, match="cannot be combined"):
        validate_config(config | {"tool_session": settings})
    for override in (
        {"network_isolation": False},
        {"max_tool_calls": 7},
        {"tool_session": config["tool_session"] | {"native_tools": ["bash"]}},
        {
            "tool_session": config["tool_session"]
            | {"files": [{"path": "/data/public", "expected_path": "/data/expected"}]}
        },
    ):
        with pytest.raises(ValueError, match="Candidate MCP composition"):
            validate_config(config | override)


def test_candidate_mcp_trace_binds_forwarded_and_successful_calls(settings):
    recorded = [
        {"role": "assistant", "tool_calls": [{"id": "call-1", "tool": "echo"}]},
        {"role": "tool_result", "tool_use_id": "call-1", "is_error": False},
    ]
    with session(settings) as owner:
        assert (
            owner.call("call-1", "echo", {"text": "normal"})["result"]["isError"]
            is False
        )
        owner.bind_candidate_tool_calls(recorded, image_composition=True)
        owner.raise_if_failed()
        owner.bind_candidate_tool_calls(
            recorded[:1]
            + [
                {"role": "tool_result", "tool_use_id": "unsupported", "is_error": False}
            ],
            image_composition=True,
        )
        with pytest.raises(ToolSessionError):
            owner.raise_if_failed()
        assert owner.receipt()["failure"] == "candidate_tool_trace_mismatch"

    with session(settings) as owner:
        owner.bind_candidate_tool_calls([], image_composition=None)
        with pytest.raises(ToolSessionError):
            owner.raise_if_failed()
        assert owner.receipt()["failure"] == "candidate_mcp_image_policy_missing"

    with session(settings) as owner:
        owner.call("call-2", "echo", {"text": "outside trajectory"})
        owner.bind_candidate_tool_calls(recorded, image_composition=True)
        with pytest.raises(ToolSessionError):
            owner.raise_if_failed()
        assert owner.receipt()["failure"] == "candidate_tool_trace_mismatch"
