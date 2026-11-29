"""Real HTTP assistant turns: tool receipts, cancellation and exact paid history."""

import json
import threading
import time

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.service import ResearchService


def setup(root, url, *, calls=3):
    store = ResultStore(str(root), "saved")
    store.append(
        BenchmarkTask("task", "Question", "GOLD-SENTINEL"),
        AgentResponse(answer="Recorded failure"),
        ScoreResult(False, 0, "GOLD-SENTINEL", "Recorded failure"),
    )
    service = ResearchService(root, resolve_credential=lambda _: "local-fixture-secret")
    service.execute(
        "connections.save",
        {
            "connection_id": "fixture",
            "expected_version": 0,
            "request_id": "connection",
            "content": {
                "name": "Fixture",
                "base_url": url,
                "model": "fixture",
                "allowed_models": ["fixture"],
                "credential_ref": "FIXTURE_KEY",
                "capabilities": {
                    "stream": True,
                    "tools": True,
                    "structured_output": False,
                },
            },
        },
    )
    source = service.execute("observe", {"run_id": "saved"})["items"][0]["source"]
    prepared = service.execute(
        "assistant.prepare",
        {
            "question": "Inspect the recorded failure",
            "sources": [source],
            "connection": {"id": "fixture", "version": 1},
            "tool_operations": ["observe"],
            "limits": limits(calls),
            "request_id": "prepare",
        },
    )
    return service, prepared["id"], source


def limits(calls):
    return {"max_calls": calls, "max_output_tokens": 128, "deadline_seconds": 15}


def call(operation="observe", arguments=None):
    return [
        {
            "id": "call-read",
            "type": "function",
            "function": {
                "name": "workspace_query",
                "arguments": json.dumps(
                    {
                        "operation": operation,
                        "arguments": {"run_id": "saved"}
                        if arguments is None
                        else arguments,
                    }
                ),
            },
        }
    ]


def answer(citation=1):
    return json.dumps(
        {
            "claims": [
                {
                    "text": "A failure was recorded",
                    "kind": "evidence",
                    "citations": [citation],
                }
            ]
        }
    )


def done(service, identity):
    until = time.monotonic() + 15
    while time.monotonic() < until:
        state = service.execute("execution.get", {"execution_id": identity})
        if state["status"] not in {"prepared", "queued", "running"}:
            return state
        time.sleep(0.01)
    pytest.fail("Assistant turn did not finish")


def start(service, identity, request="start"):
    return service.execute(
        "execution.start", {"execution_id": identity, "request_id": request}
    )


def test_tools_followup_and_restart_reopen_one_canonical_conversation(
    tmp_path, receiver
):
    url, received = receiver
    received["responses"] = [call(), answer(2), answer()]
    service, identity, source = setup(tmp_path, url)
    source_bytes = (tmp_path / "saved.jsonl").read_bytes()
    try:
        start(service, identity)
        first = done(service, identity)
        assert first["status"] == "completed", first.get("error")
        assert len(received["calls"]) == 2
        assert (
            first["results"][-1]["analysis"]["claims"][0]["sources"][0]["operation"]
            == "observe"
        )
        second_request = received["calls"][1]["messages"]
        assert second_request[-1]["role"] == "tool"
        assert json.loads(second_request[-1]["content"])["citation"] == 2
        assert "GOLD-SENTINEL" not in json.dumps(received["calls"])
        arguments = {
            "execution_id": identity,
            "question": "Explain the same evidence",
            "expected_cursor": first["event_cursor"],
            "limits": limits(1),
            "request_id": "follow-up",
        }
        receipt = service.execute("assistant.continue", arguments)
        assert service.execute("assistant.continue", arguments) == receipt
        with pytest.raises(ReviewConflict):
            service.execute("assistant.continue", {**arguments, "request_id": "stale"})
        start(service, identity, "start-follow-up")
        final = done(service, identity)
        assert final["status"] == "completed", final.get("error")
        assert final["turn_index"] == 1
        assert len(final["dispatched"]) == 3
        assert (
            sum(result["usage"]["completion_tokens"] for result in final["results"])
            == 6
        )
        assert received["calls"][-1]["messages"][-1] == {
            "role": "user",
            "content": arguments["question"],
        }
        retained = service.execute("assistant.conversation", {"execution_id": identity})
        assert retained["authority"] == "execution_events"
    finally:
        service.close()
    reopened = ResearchService(tmp_path)
    try:
        assert (
            reopened.execute("assistant.conversation", {"execution_id": identity})
            == retained
        )
        assert reopened.execute("execution.get", {"execution_id": identity})[
            "sources"
        ] == [source]
        assert len(received["calls"]) == 3
        assert (tmp_path / "saved.jsonl").read_bytes() == source_bytes
    finally:
        reopened.close()


def test_unadmitted_model_write_retains_reply_without_an_effect(tmp_path, receiver):
    url, received = receiver
    received["responses"] = [call("assets.save", {})]
    service, identity, _ = setup(tmp_path, url)
    try:
        start(service, identity)
        state = done(service, identity)
        assert state["status"] == "failed"
        assert "outside" in state["error"]["message"]
        assert len(state["results"]) == len(received["calls"]) == 1
        assert service.execute("assets.list", {"kind": "prompt"}) == []
        replay = service.execute("assistant.conversation", {"execution_id": identity})
        assert replay["messages"][-1]["tool_calls"][0]["id"] == "call-read"
    finally:
        service.close()


def test_cancel_during_tool_read_retains_receipt_and_never_dispatches_next_call(
    tmp_path, receiver
):
    url, received = receiver
    received["responses"] = [call(), answer(2)]
    service, identity, _ = setup(tmp_path, url)
    entered, release = threading.Event(), threading.Event()
    query = service.runtime.assistant_query

    def blocked(value, context):
        entered.set()
        assert release.wait(10)
        return query(value, context)

    service.runtime.assistant_query = blocked
    try:
        start(service, identity)
        assert entered.wait(10)
        service.execute(
            "execution.cancel", {"execution_id": identity, "request_id": "cancel"}
        )
        release.set()
        state = done(service, identity)
        assert state["status"] == "cancelled"
        assert len(state["query_evidence"]) == 1
        assert len(received["calls"]) == 1
        replay = service.execute("assistant.conversation", {"execution_id": identity})
        assert replay["messages"][-1]["role"] == "tool"
        assert replay["messages"][-1]["tool_call_id"] == "call-read"
    finally:
        release.set()
        service.close()


def test_projection_failure_preserves_raw_transcript_and_usage(
    tmp_path, receiver, monkeypatch
):
    from alphadiana.services.research import assistant

    url, received = receiver
    received["responses"] = [answer()]
    service, identity, _ = setup(tmp_path, url)

    def fail(*_):
        raise KeyError("projection interrupted")

    monkeypatch.setattr(assistant, "complete_assistant", fail)
    try:
        start(service, identity)
        state = done(service, identity)
        assert state["status"] == "invalid_output"
        assert state["results"][0]["usage"]["completion_tokens"] == 2
        replay = service.execute("assistant.conversation", {"execution_id": identity})
        assert replay["messages"][-1]["content"] == answer()
        start(service, identity, "reopen-completed")
        assert len(received["calls"]) == 1
    finally:
        service.close()


def test_budget_exhaustion_keeps_tool_evidence_without_an_extra_request(
    tmp_path, receiver
):
    url, received = receiver
    received["responses"] = [call(), answer(2)]
    service, identity, _ = setup(tmp_path, url, calls=1)
    try:
        start(service, identity)
        state = done(service, identity)
        assert state["status"] == "failed"
        assert "call budget exhausted" in state["error"]["message"]
        assert len(state["query_evidence"]) == len(received["calls"]) == 1
    finally:
        service.close()


def test_worker_interruption_requires_reconciliation_and_never_replays_tool(
    tmp_path, receiver
):
    url, received = receiver
    received["responses"] = [call(), answer(2)]
    service, identity, _ = setup(tmp_path, url)

    def interrupted(*_):
        raise SystemExit("Simulated worker interruption after tool admission")

    service.runtime.assistant_query = interrupted
    try:
        start(service, identity)
        state = done(service, identity)
        assert state["status"] == "uncertain"
        events = service.execute("execution.events", {"execution_id": identity})[
            "items"
        ]
        assert any(event["kind"] == "tool_started" for event in events)
    finally:
        service.close()
    reopened = ResearchService(
        tmp_path, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        recovered = reopened.execute("execution.recover", {"execution_id": identity})
        assert recovered["status"] == "uncertain"
        with pytest.raises(ReviewConflict, match="reconcile"):
            start(reopened, identity, "restart")
        assert len(received["calls"]) == 1
        assert reopened.execute("assistant.conversation", {"execution_id": identity})[
            "messages"
        ][-1]["tool_calls"]
    finally:
        reopened.close()


def test_revoked_credential_blocks_the_next_tool_round(tmp_path, receiver):
    from alphacore.access import AccessStore

    url, received = receiver
    received["responses"] = [call(), answer(2)]
    local, _, _ = setup(tmp_path / "results", url)
    local.close()
    authority = AccessStore(tmp_path / "identities")
    authority.register_workspace("alpha", "Alpha", tmp_path / "results")
    authority.bootstrap("admin", "correct-admin-password", ["alpha"])
    token = authority.login("admin", "correct-admin-password")["token"]
    admin = authority.authenticate(token, "alpha")
    key = authority.create_key(admin, scopes=["read", "trial"])
    actor = authority.authenticate(key["token"], "alpha")
    service = ResearchService(
        tmp_path / "results",
        workspace_id="alpha",
        local_mode=False,
        identity_path=authority.path,
        resolve_credential=lambda _: "local-fixture-secret",
    )
    try:
        source = service.execute("observe", {"run_id": "saved"}, actor=actor)["items"][
            0
        ]["source"]
        prepared = service.execute(
            "assistant.prepare",
            {
                "question": "Inspect",
                "sources": [source],
                "tool_operations": ["observe"],
                "connection": {"id": "fixture", "version": 1},
                "limits": limits(3),
                "request_id": "scoped",
            },
            actor=actor,
        )
        query = service.runtime.assistant_query

        def revoke_after_read(value, context):
            result = query(value, context)
            authority.revoke(admin, credential_id=key["credential_id"])
            return result

        service.runtime.assistant_query = revoke_after_read
        service.execute(
            "execution.start",
            {"execution_id": prepared["id"], "request_id": "start-scoped"},
            actor=actor,
        )
        until = time.monotonic() + 15
        while time.monotonic() < until:
            state = service.runtime.get_execution(execution_id=prepared["id"])
            if state["status"] not in {"prepared", "queued", "running"}:
                break
            time.sleep(0.01)
        assert state["status"] == "failed", state.get("error")
        assert state["error"]["type"] == "AccessDenied"
        assert len(state["query_evidence"]) == len(received["calls"]) == 1
        assert "GOLD-SENTINEL" not in json.dumps(received["calls"])
    finally:
        service.close()
