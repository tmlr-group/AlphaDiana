"""Exercise real stdio MCP, host endpoint, Pi extension and native solve binding."""

import hashlib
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


def test_sealed_configuration_drift_is_fatal(settings, tmp_path):
    bound = tmp_path / "backend.json"
    bound.write_bytes(b"original")
    settings["files"] = [
        {"path": str(bound), "sha256": hashlib.sha256(b"original").hexdigest()}
    ]
    with session(settings) as owner:
        bound.write_bytes(b"changed")
        assert (
            owner.call("a", "echo", {"text": "x"})["error"]
            == "invalid_or_changed_input"
        )
    with pytest.raises(ToolSessionError):
        owner.raise_if_failed()
    assert owner.receipt()["actual_calls"] == 0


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
                    "catalog_sha256": owner.receipt()["catalog_sha256"],
                }
            ).encode(),
            headers={"Authorization": "Bearer " + client["key"]},
        )
        with urllib.request.urlopen(request) as response:
            assert response.status == 200
    owner.raise_if_failed(require_ready=True)


@pytest.mark.skipif(not NODE, reason="Node is required to run the actual extension")
def test_extension_forwards_catalog_arguments_and_errors(settings, tmp_path):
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
  on: (name, handler) => handlers.set(name, handler)}});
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
    owner.raise_if_failed(require_ready=True)
    assert owner.receipt()["actual_calls"] == 2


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


def test_pi_legacy_identity_matches_the_published_fixture():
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
    # Captured from the unchanged, published Pi identity implementation.
    assert agent.execution_identity() == (
        "sha256:254cce9868ecd33e7c8c071e9d4c203b87e749b91fc39151874e4a500893614d"
    )
    assert agent.campaign_execution_identity() != agent.execution_identity()
