"""Actual Core SDK/HTTP streaming and durable restart/cancel admission."""

import json
import threading
import time

import pytest

from alphadiana.results.review import ReviewConflict
from alphadiana.services.research.executions import NativeExecutions
from alphadiana.services.research.studio import StudioWorkspace


def prepared(tmp_path, url, count=1, *, request_id="prepare", settings=None):
    studio = StudioWorkspace(tmp_path)
    studio.save_asset(
        asset_id="prompt",
        expected_version=0,
        content={
            "type": "text",
            "name": "Greeting",
            "folder": "",
            "tags": [],
            "template": "Hello {{name}}",
            "references": {},
            "config": settings or {},
        },
        request_id="prompt",
    )
    studio.save_connection(
        connection_id="local",
        expected_version=0,
        content={
            "name": "Local receiver",
            "base_url": url,
            "model": "fixture",
            "allowed_models": ["fixture"],
            "credential_ref": "FIXTURE_KEY",
            "capabilities": {
                "stream": True,
                "tools": False,
                "structured_output": settings is not None,
            },
        },
        request_id="connection",
    )
    return studio.prepare_trial(
        name="Comparison",
        variants=[
            {
                "name": str(i),
                "prompt": {"id": "prompt", "version": 1},
                "variables": {"name": "Xuan"},
                "skills": [],
                "config": {},
                "connection": {"id": "local", "version": 1},
            }
            for i in range(count)
        ],
        limits={"max_calls": count, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id=request_id,
    )


def wait_done(runtime, identity):
    until = time.monotonic() + 15
    while time.monotonic() < until:
        state = runtime.get_execution(execution_id=identity)
        if state["status"] not in {"prepared", "queued", "running"}:
            return state
        time.sleep(0.02)
    pytest.fail("execution did not reach a terminal state")


def test_actual_sdk_stream_and_no_duplicate_paid_dispatch(tmp_path, receiver):
    url, state = receiver
    trial = prepared(tmp_path, url, 2)
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == "completed", result.get("error")
        assert [r["content"] for r in result["results"]] == ["Hello world"] * 2
        assert result["results"][0]["usage"]["completion_tokens"] == 2
        assert len(state["calls"]) == 2
        assert all(c["max_tokens"] == 128 for c in state["calls"])
        events = runtime.execution_events(execution_id=trial["id"], limit=1000)
        assert any(e["kind"] == "text_delta" for e in events["items"])
        assert "local-fixture-secret" not in json.dumps(result)
        runtime.start_execution(execution_id=trial["id"], request_id="start-again")
    finally:
        runtime.close()
    assert len(state["calls"]) == 2
    reopened = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        assert (
            reopened.get_execution(execution_id=trial["id"])["results"]
            == result["results"]
        )
    finally:
        reopened.close()


def test_cancel_during_stream_does_not_dispatch_second_variant(tmp_path, receiver):
    url, state = receiver
    state["delay"] = 0.15
    trial = prepared(tmp_path, url, 2)
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        assert state["entered"].wait(5)
        runtime.cancel_execution(execution_id=trial["id"], request_id="cancel")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == "cancelled"
        assert len(state["calls"]) == 1
    finally:
        runtime.close()


def test_failure_never_retries_and_missing_credential_never_dispatches(
    tmp_path, receiver
):
    url, state = receiver
    state["error"] = True
    trial = prepared(tmp_path, url)
    runtime = NativeExecutions(tmp_path, resolve_credential=lambda _: "")
    try:
        with pytest.raises(ValueError, match="credential"):
            runtime.start_execution(execution_id=trial["id"], request_id="missing")
        assert not state["calls"]
        runtime.resolve_credential = lambda _: "local-fixture-secret"
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == "failed" and len(state["calls"]) == 1
        assert result["error"]["provider_completion"] == "unknown"
    finally:
        runtime.close()


@pytest.mark.parametrize("failed", [False, True])
def test_request_identity_survives_native_completion_failure_and_reopen(
    tmp_path, receiver, failed
):
    url, state = receiver
    state.update(
        error=failed,
        gateway_headers={
            "x-request-id": "serving-request",
            "x-irrelevant-trace-id": "a" * 32,
            "x-irrelevant-observation-id": "b" * 16,
        },
    )
    trial = prepared(tmp_path, url)
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == ("failed" if failed else "completed")
        identity = (
            result["error"]["response_identity"]
            if failed
            else result["results"][0]["backend_metadata"]["response_identity"]
        )
        assert identity["request_id"] == "serving-request"
        events = runtime.execution_events(execution_id=trial["id"], limit=1000)["items"]
        assert (
            len([e for e in events if e["kind"] == "provider_response_received"]) == 1
        )
        assert len(state["calls"]) == 1
    finally:
        runtime.close()
    reopened = NativeExecutions(tmp_path, resolve_credential=lambda _: "")
    try:
        assert reopened.get_execution(execution_id=trial["id"]) == result
        assert len(state["calls"]) == 1
    finally:
        reopened.close()


@pytest.mark.parametrize("first_text", ["not JSON", "[" * 20000 + "]" * 20000])
def test_invalid_structured_reply_retains_paid_reply_usage_and_gateway(
    tmp_path, receiver, first_text
):
    url, state = receiver
    state.update(
        first_text=first_text,
        gateway_headers={"x-request-id": "serving-request"},
    )
    trial = prepared(
        tmp_path, url, settings={"response_format": {"type": "json_object"}}
    )
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == "invalid_output", result.get("error")
        retained = result["results"][0]
        assert retained["validation_error"]
        assert retained["content"] == first_text + "world"
        assert retained["usage"]["completion_tokens"] == 2
        assert (
            retained["backend_metadata"]["response_identity"]["request_id"]
            == "serving-request"
        )
        assert len(state["calls"]) == 1
    finally:
        runtime.close()


def test_restart_unknown_dispatch_requires_reconciliation(tmp_path, receiver):
    url, _ = receiver
    trial = prepared(tmp_path, url)
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        with runtime._read() as db:
            db.execute(
                "UPDATE executions SET status='running' WHERE id=?", (trial["id"],)
            )
            db.commit()
        recovered = runtime.recover_execution(execution_id=trial["id"])
        assert recovered["status"] == "uncertain"
        with pytest.raises(ReviewConflict, match="reconcile"):
            runtime.start_execution(execution_id=trial["id"], request_id="restart")
    finally:
        runtime.close()


@pytest.mark.parametrize("late_text", [False, True])
def test_terminal_usage_choice_is_accounting_only(tmp_path, receiver, late_text):
    url, state = receiver
    state["empty_usage_choice"] = True
    state["late_text"] = late_text
    trial = prepared(tmp_path, url)
    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        result = wait_done(runtime, trial["id"])
        assert result["status"] == ("failed" if late_text else "completed")
        if not late_text:
            assert result["results"][0]["usage"]["completion_tokens"] == 2
        assert len(state["calls"]) == 1
    finally:
        runtime.close()


def test_recovery_rejects_path_like_identity_before_touching_leases(tmp_path):
    runtime = NativeExecutions(tmp_path, resolve_credential=lambda _: "unused")
    try:
        with pytest.raises(FileNotFoundError):
            runtime.recover_execution(execution_id="../../forged")
        assert not (tmp_path / "forged.lock").exists()
    finally:
        runtime.close()


def test_close_cancels_active_provider_calls_and_leaves_queued_work_for_explicit_start(
    tmp_path, receiver, monkeypatch
):
    from alphadiana.services.research import executions

    url, state = receiver
    prepared_runs = [
        prepared(tmp_path, url, request_id=f"prepare-{i}") for i in range(3)
    ]
    active = threading.Barrier(3)
    calls = []
    original = executions.generate

    def block_until_cancelled(*args, control, request_id, **kwargs):
        calls.append(request_id)
        active.wait(timeout=5)
        assert control.cancel.wait(timeout=5)
        control.check()

    runtime = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    monkeypatch.setattr(executions, "generate", block_until_cancelled)
    try:
        for i, trial in enumerate(prepared_runs):
            runtime.start_execution(execution_id=trial["id"], request_id=f"start-{i}")
        active.wait(timeout=5)
    finally:
        runtime.close()
    assert set(calls) == {f"{row['id']}:0" for row in prepared_runs[:2]}
    assert not state["calls"]
    assert {
        runtime.get_execution(execution_id=trial["id"])["status"]
        for trial in prepared_runs[:2]
    } == {"cancelled"}
    queued = prepared_runs[2]["id"]
    assert runtime.get_execution(execution_id=queued)["status"] == "queued"

    monkeypatch.setattr(executions, "generate", original)
    with pytest.raises(RuntimeError, match="closed"):
        runtime.start_execution(execution_id=queued, request_id="start-2")
    reopened = NativeExecutions(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        reopened.start_execution(execution_id=queued, request_id="start-2")
        assert wait_done(reopened, queued)["status"] == "completed"
        assert len(state["calls"]) == 1
    finally:
        reopened.close()
