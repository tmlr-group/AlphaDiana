"""Restricted measurement-tool service tests."""

from __future__ import annotations

import http.client
import json
import os
import shlex
import sys
import threading
import time
from urllib.parse import urlsplit

import pytest

pytest.importorskip("alphadiana.harness.base")

import alphadiana.measurement.sandbox as sandbox_module
from alphadiana.measurement.sandbox import PythonSandbox, ToolServer

_IMAGE = os.environ.get("ALPHAHEBE_MEASUREMENT_IMAGE", "")
_REQUEST = {
    "schema_version": "alphahebe.diana-measurement.v1",
    "dataset_revision": "dataset-2026-09-15",
    "task_id": "item-1",
    "sample_index": 0,
    "problem": "Compute 2 + 2.",
    "answer_type": "exactMatch",
    "attachment_refs": [],
    "solver_final_answer": "4",
    "solver_trajectory": [],
    "solver_trajectory_ref": None,
    "solver_record_digest": "a" * 64,
}


def test_tool_server_start_failure_closes_listener(monkeypatch):
    owner = ToolServer(sandbox=_FakeSandbox())
    listeners = []
    original_server = sandbox_module.ThreadingHTTPServer

    def bind(*args, **kwargs):
        listener = original_server(*args, **kwargs)
        listeners.append(listener)
        return listener

    def fail(_thread):
        raise RuntimeError("could not start measurement listener")

    monkeypatch.setattr(sandbox_module, "ThreadingHTTPServer", bind)
    monkeypatch.setattr(threading.Thread, "start", fail)
    with pytest.raises(RuntimeError, match="could not start measurement listener"):
        with owner:
            pytest.fail("startup should have failed")
    assert listeners[0].socket.fileno() == -1


class _FakeSandbox:
    def __init__(self) -> None:
        self.records = ()

    def run(self, code: str) -> dict[str, object]:
        return {"ok": True, "result": {"received": code}, "output": ""}


def _post(
    url: str,
    token: str,
    payload: object,
    *,
    path: str = "/tool/python",
    supplied_token: str | None = None,
):
    parsed = urlsplit(url)
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=3)
    body = json.dumps(payload).encode()
    connection.request(
        "POST",
        path,
        body=body,
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            "X-Measurement-Session": token if supplied_token is None else supplied_token,
        },
    )
    response = connection.getresponse()
    return response.status, json.loads(response.read())


def test_tool_server_authenticates_exact_python_route_and_records_calls():
    fake = _FakeSandbox()
    with ToolServer(sandbox=fake) as server:
        status, body = _post(
            server.url,
            server.session_token,
            {"code": "result = 1"},
            supplied_token="bad",
        )
        assert status == 401
        assert body == {"ok": False, "error": "unauthorized"}

        status, body = _post(server.url, server.session_token, {"code": "result = 1"})
        assert status == 200
        assert body["ok"] is True
        assert body["result"] == {"received": "result = 1"}

        event = {
            "type": "message_end",
            "stopReason": "error",
            "message": {"role": "assistant", "content": "partial"},
        }
        status, body = _post(
            server.url,
            server.session_token,
            event,
            path="/event",
        )
        assert status == 200
        assert body == {"ok": True}
        assert server.events == [event]

        status, body = _post(
            server.url,
            server.session_token,
            event,
            path="/event",
            supplied_token="bad",
        )
        assert status == 401
        assert body == {"ok": False, "error": "unauthorized"}

        for index in range(80):
            status, body = _post(
                server.url,
                server.session_token,
                {"type": "message_end", "index": index, "payload": "x" * 4096},
                path="/event",
            )
            assert status == 200 and body == {"ok": True}
        encoded_events = sum(len(json.dumps(value).encode()) for value in server.events)
        assert len(server.events) <= 128
        assert encoded_events <= 256 * 1024

        status, body = _post(
            server.url,
            server.session_token,
            {"code": "result = 1", "context": _REQUEST},
        )
        assert status == 400
        assert body["error"] == "invalid_tool_payload"
        assert len(server.records) == 0

    assert server._server is None  # type: ignore[attr-defined]


def test_sandbox_requires_immutable_image_and_finite_settings():
    with pytest.raises(ValueError, match="immutable"):
        PythonSandbox("python:3.12", 1, _REQUEST)
    with pytest.raises(ValueError, match="finite"):
        PythonSandbox("sha256:" + "a" * 64, float("inf"), _REQUEST)


def test_tool_server_enforces_call_limit_and_absolute_deadline():
    fake = _FakeSandbox()
    with ToolServer(
        sandbox=fake,
        max_calls=1,
        deadline=time.monotonic() - 1,
    ) as server:
        assert server.run("result = 1") == {"ok": False, "error": "python_tool_timeout"}
        assert server.run("result = 2") == {"ok": False, "error": "python_tool_call_limit"}


@pytest.mark.parametrize("use_interpreter_alias", [False, True], ids=["current", "unicode-space"])
def test_attached_writer_honors_deadline_when_child_never_reads_stdin(
    tmp_path, use_interpreter_alias
):
    interpreter = sys.executable
    if use_interpreter_alias:
        alias = tmp_path / "interpreter files café" / "python executable"
        alias.parent.mkdir()
        alias.symlink_to(sys.executable)
        interpreter = str(alias)
    child = tmp_path / "no-reader"
    # Kernel shebang parsing cannot quote interpreter paths containing spaces.
    child.write_text(
        f"#!/bin/sh\nexec {shlex.quote(interpreter)} -c 'import time; time.sleep(5)'\n"
    )
    child.chmod(0o755)

    class _CLI:
        binary = str(child)

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        sandbox_module._bounded_start_attached(
            _CLI(),
            "unused-container",
            payload="x" * 1_000_000,
            timeout=0.2,
            limit=1024,
        )
    assert time.monotonic() - started < 2


def test_create_without_returned_id_still_removes_labeled_container(monkeypatch):
    removed = []

    class FakeCLI:
        def __init__(self, *, default_timeout):
            self.default_timeout = default_timeout

        def rootless(self):
            return True

        def create(self, *_args, **_kwargs):
            return ""

        def list_ids(self, *, labels):
            assert labels["alphahebe.measurement.id"].startswith("alphahebe-python-")
            return ["orphaned-container"]

    monkeypatch.setattr(sandbox_module, "PodmanCLI", FakeCLI)
    monkeypatch.setattr(
        sandbox_module,
        "remove_container",
        lambda _cli, container: removed.append(container),
    )
    sandbox = PythonSandbox("sha256:" + "a" * 64, 1, _REQUEST)
    result = sandbox.run("result = 1")
    assert result == {"ok": False, "error": "python_sandbox_container_error", "output": ""}
    assert removed == ["orphaned-container"]


@pytest.mark.skipif(not _IMAGE, reason="set ALPHAHEBE_MEASUREMENT_IMAGE for real container checks")
def test_real_server_stop_cancels_active_container_and_joins_request():
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

    sandbox = PythonSandbox(_IMAGE, 30, _REQUEST)
    server = ToolServer(sandbox=sandbox)
    server.start()
    outcome = {}

    def request() -> None:
        outcome["response"] = _post(server.url, server.session_token, {"code": "while True: pass"})

    worker = threading.Thread(target=request)
    worker.start()
    end = time.monotonic() + 10
    while not sandbox._active and time.monotonic() < end:  # type: ignore[attr-defined]
        time.sleep(0.02)
    assert sandbox._active  # type: ignore[attr-defined]
    server.stop()
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert outcome["response"][1]["error"] == "python_tool_cancelled"
    assert not sandbox._active  # type: ignore[attr-defined]
    assert PodmanCLI().list_ids(labels={"alphahebe.measurement": "python-tool"}) == []


@pytest.mark.skipif(not _IMAGE, reason="set ALPHAHEBE_MEASUREMENT_IMAGE for real container checks")
def test_real_container_receives_only_canonical_context_and_has_no_network(tmp_path):
    host_sentinel = tmp_path / "host-only-secret"
    host_sentinel.write_text("PRIVATE_HOST_SENTINEL")
    sandbox = PythonSandbox(_IMAGE, 15, _REQUEST)
    result = sandbox.run(
        f"""
import socket
from pathlib import Path
result = {{
    "task": task,
    "answer": answer,
    "trajectory": trajectory,
    "answer_type": answer_type,
    "attachments": attachments,
    "request_keys": sorted(request),
    "host_mount": Path({str(host_sentinel)!r}).exists(),
}}
try:
    socket.create_connection(("1.1.1.1", 80), timeout=0.5)
    result["network"] = "open"
except Exception as exc:
    result["network"] = type(exc).__name__
"""
    )
    assert result["ok"] is True
    observed = result["result"]
    assert observed["task"] == _REQUEST["problem"]
    assert observed["answer"] == _REQUEST["solver_final_answer"]
    assert observed["trajectory"] == []
    assert observed["answer_type"] == _REQUEST["answer_type"]
    assert observed["attachments"] == []
    assert observed["request_keys"] == sorted(_REQUEST)
    assert observed["host_mount"] is False
    assert observed["network"] != "open"
    assert sandbox.records[-1].ok is True


@pytest.mark.skipif(not _IMAGE, reason="set ALPHAHEBE_MEASUREMENT_IMAGE for real container checks")
def test_real_container_bounds_stdout_and_cleans_up_after_timeout():
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

    sandbox = PythonSandbox(_IMAGE, 2, _REQUEST, output_limit=32 * 1024)
    spam = sandbox.run("import os; os.write(1, b'x' * 2_000_000)")
    assert spam["ok"] is False
    assert spam["error"] == "python_tool_output_limit"
    assert sandbox.records[-1].truncated is True
    assert PodmanCLI().list_ids(labels={"alphahebe.measurement": "python-tool"}) == []

    timed_out = sandbox.run("while True: pass")
    assert timed_out["ok"] is False
    assert timed_out["error"] == "python_tool_timeout"
    assert sandbox.records[-1].ok is False
    assert PodmanCLI().list_ids(labels={"alphahebe.measurement": "python-tool"}) == []

    exited = sandbox.run("import os; os._exit(17)")
    assert exited["ok"] is False
    assert exited["error"] == "python_execution_error"
    assert PodmanCLI().list_ids(labels={"alphahebe.measurement": "python-tool"}) == []


@pytest.mark.skipif(not _IMAGE, reason="Set ALPHAHEBE_MEASUREMENT_IMAGE for real container tests")
@pytest.mark.parametrize("payload", [b'{"ok":[]}', b"[" * 2000 + b"]" * 2000])
def test_real_container_malformed_protocol_is_recorded_as_tool_failure(payload):
    sandbox = PythonSandbox(_IMAGE, 10, _REQUEST)
    result = sandbox.run(f"import os; os.write(1, {payload!r}); os._exit(0)")
    assert result["ok"] is False
    assert result["error"] == "python_tool_protocol_error"
    assert len(sandbox.records) == 1
    assert sandbox.records[0].error == "python_tool_protocol_error"
