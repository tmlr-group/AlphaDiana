"""Protected evidence inputs, validated citations and resumable public exports."""

import json
import threading
import time

import pytest
from alphacore.storage import FileLease

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.assistant import complete_assistant
from alphadiana.services.research.exports import ExportJobs
from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.service import ResearchService


@pytest.fixture
def evidence(tmp_path):
    store = ResultStore(str(tmp_path), "saved")
    for i in range(5):
        store.append(
            BenchmarkTask(
                f"task-{i}",
                "Public task",
                "PRIVATE-GOLD",
                metadata={"reference": "PRIVATE-GOLD"},
            ),
            AgentResponse(
                answer="Output",
                raw_output="Authorization: Bearer PRIVATE-CREDENTIAL\nbare-configured-key",
                trajectory=[
                    {
                        "role": "assistant",
                        "content": {"text": "Public", "ground_truth": "NESTED-GOLD"},
                    }
                ],
            ),
            ScoreResult(False, 0, "PRIVATE-GOLD", "Output"),
        )
    return tmp_path


def connection(service):
    return service.execute(
        "connections.save",
        {
            "connection_id": "local",
            "expected_version": 0,
            "content": {
                "name": "Local",
                "base_url": "http://127.0.0.1:9999/v1",
                "model": "fixture",
                "allowed_models": ["fixture"],
                "credential_ref": "LOCAL_KEY",
                "capabilities": {
                    "stream": True,
                    "tools": False,
                    "structured_output": False,
                },
            },
            "request_id": "connection",
        },
    )


def test_search_inspect_assistant_and_exports_share_protected_projection(evidence):
    service = ResearchService(
        evidence, resolve_credential=lambda _: "bare-configured-key"
    )
    try:
        connection(service)
        sources = service.execute("observe", {"run_id": "saved"})["items"]
        for query in ["PRIVATE-CREDENTIAL", "bare-configured-key", "NESTED-GOLD"]:
            assert not service.execute("observe", {"run_id": "saved", "search": query})[
                "items"
            ]
        inspected = service.execute("inspect", {"source": sources[0]["source"]})
        assert inspected["projection"]["masked"]
        prepared = service.execute(
            "assistant.prepare",
            {
                "question": "What happened?",
                "sources": [sources[0]["source"]],
                "connection": {"id": "local", "version": 1},
                "limits": {
                    "max_calls": 1,
                    "max_output_tokens": 128,
                    "deadline_seconds": 10,
                },
                "request_id": "assistant",
            },
        )
        page = service.execute("export.cohort", {"run_ids": ["saved"]})
        for sentinel in [
            "PRIVATE-CREDENTIAL",
            "bare-configured-key",
            "NESTED-GOLD",
            "PRIVATE-GOLD",
        ]:
            assert sentinel not in json.dumps([inspected, prepared, page])
        assert (
            service.execute(
                "assistant.prepare",
                {
                    "question": "What happened?",
                    "sources": [sources[0]["source"]],
                    "connection": {"id": "local", "version": 1},
                    "limits": {
                        "max_calls": 1,
                        "max_output_tokens": 128,
                        "deadline_seconds": 10,
                    },
                    "request_id": "assistant",
                },
            )
            == prepared
        )
    finally:
        service.close()


def test_investigation_citations_and_owner_validated_drafts(evidence, receiver):
    from alphadiana.services.research.monitoring import empty_query

    url, received = receiver
    service = ResearchService(
        evidence, resolve_credential=lambda _: "bare-configured-key"
    )
    try:
        initial = connection(service)
        service.execute(
            "connections.save",
            {
                "connection_id": "local",
                "expected_version": 1,
                "content": {**initial["content"], "base_url": url},
                "request_id": "local-receiver",
            },
        )
        source = service.execute("observe", {"run_id": "saved"})["items"][0]["source"]
        queries = [{"operation": "workflow.report", "arguments": {"source": source}}]
        checked = service.execute("assistant.evidence", {"queries": queries})
        assert checked[0]["result"]["source"] == source
        with pytest.raises(ValueError, match="unavailable"):
            service.execute(
                "assistant.evidence",
                {"queries": [{"operation": "execution.start", "arguments": {}}]},
            )
        prompt = {
            "asset_id": "proposed",
            "expected_version": 0,
            "content": {
                "type": "text",
                "name": "Proposed prompt",
                "folder": "",
                "tags": [],
                "template": "Public question",
                "references": {},
                "config": {},
            },
        }
        received["reply"] = json.dumps(
            {
                "claims": [
                    {
                        "text": "Recorded interactions",
                        "kind": "evidence",
                        "citations": [2],
                    }
                ],
                "drafts": [{"operation": "assets.save", "arguments": prompt}],
            }
        )
        prepared = service.execute(
            "assistant.prepare",
            {
                "question": "Inspect and propose a prompt",
                "sources": [source],
                "queries": queries,
                "allow_drafts": True,
                "connection": {"id": "local", "version": 2},
                "limits": {
                    "max_calls": 1,
                    "max_output_tokens": 128,
                    "deadline_seconds": 10,
                },
                "request_id": "investigate",
            },
        )
        service.execute(
            "execution.start",
            {"execution_id": prepared["id"], "request_id": "start-investigation"},
        )
        until = time.monotonic() + 15
        while time.monotonic() < until:
            state = service.execute("execution.get", {"execution_id": prepared["id"]})
            if state["status"] not in {"prepared", "queued", "running"}:
                break
            time.sleep(0.02)
        assert state["status"] == "completed", state.get("error")
        assert (
            state["results"][0]["analysis"]["claims"][0]["sources"][0]["operation"]
            == "workflow.report"
        )
        assert not service.execute("assets.list", {"kind": "prompt"})
        rubric = service.execute(
            "put_rubric",
            {
                "definition": {
                    "name": "Valid",
                    "version": "1",
                    "dimensions": [
                        {"name": "valid", "type": "boolean", "description": "Valid"}
                    ],
                },
                "request_id": "draft-rubric",
            },
        )
        evaluator = {
            "evaluator_id": "proposed-evaluator",
            "expected_version": 0,
            "content": {
                "name": "Proposed evaluator",
                "kind": "builtin",
                "input_scope": "observation",
                "rubric_id": rubric["id"],
                "dimension": "valid",
                "protocol": {
                    "dataset_revision": "a" * 40,
                    "answer_type": "exactMatch",
                    "scope": "development",
                },
                "program": {"operator": "nonempty", "argument": None},
                "connection": None,
            },
        }
        dashboard = {
            "dashboard_id": "proposed-dashboard",
            "expected_version": 0,
            "content": {
                "schema": "diana.dashboard.v1",
                "name": "Proposed dashboard",
                "widgets": [
                    {
                        "key": "w",
                        "name": "Quality",
                        "query": empty_query(run_ids=["saved"]),
                        "view": "table",
                    }
                ],
                "layout": ["w"],
            },
        }
        for operation, args, listing in [
            ("assets.save", prompt, "assets.list"),
            ("evaluator.save", evaluator, "evaluator.list"),
            ("dashboard.save", dashboard, "dashboard.list"),
        ]:
            action = service.execute(
                "assistant.action_preview",
                {
                    "execution_id": prepared["id"],
                    "operation": operation,
                    "arguments": args,
                    "request_id": "preview-" + operation,
                },
            )
            query = {"kind": "prompt"} if listing == "assets.list" else {}
            assert not service.execute(listing, query)
            assert action["content"]["validated_preview"]
            result = service.execute(
                "assistant.action_approve",
                {"action_id": action["id"], "approved": True},
            )
            assert (
                service.execute(
                    "assistant.action_approve",
                    {"action_id": action["id"], "approved": True},
                )
                == result
            )
            assert len(service.execute(listing, query)) == 1
        assert len(received["calls"]) == 1
        assert all(
            secret not in json.dumps(received["calls"])
            for secret in [
                "PRIVATE-GOLD",
                "NESTED-GOLD",
                "PRIVATE-CREDENTIAL",
                "bare-configured-key",
            ]
        )
    finally:
        service.close()


def test_assistant_claim_citations_and_hypotheses_remain_distinct():
    source = {"run_id": "saved", "line": 1, "sha256": "a" * 64}
    valid = complete_assistant(
        {
            "content": json.dumps(
                {
                    "claims": [
                        {
                            "text": "The model produced output",
                            "kind": "evidence",
                            "citations": [1],
                        },
                        {
                            "text": "A retry may help",
                            "kind": "hypothesis",
                            "citations": [],
                        },
                    ]
                }
            )
        },
        {"sources": [source]},
    )
    assert valid["claims"][0]["sources"] == [source]
    assert valid["claims"][1]["kind"] == "hypothesis" and not valid["actions_executed"]
    with pytest.raises(ValueError, match="outside"):
        complete_assistant(
            {
                "content": json.dumps(
                    {
                        "claims": [
                            {
                                "text": "Unverifiable",
                                "kind": "evidence",
                                "citations": [2],
                            }
                        ]
                    }
                )
            },
            {"sources": [source]},
        )
    with pytest.raises(ValueError, match="outside"):
        complete_assistant(
            {
                "content": json.dumps(
                    {
                        "claims": [
                            {"text": "Uncited", "kind": "evidence", "citations": []}
                        ]
                    }
                )
            },
            {"sources": [source]},
        )


def wait_export(jobs, identity, statuses):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        state = jobs.get_export(export_id=identity)
        if state["content"]["status"] in statuses:
            return state
        time.sleep(0.02)
    pytest.fail("export did not reach expected state")


def test_export_cancel_restart_resume_preserves_page_digests(evidence, monkeypatch):
    jobs = ExportJobs(evidence)
    original = GovernanceWorkspace.export_cohort
    entered, release = threading.Event(), threading.Event()

    def pause_second_page(self, **kwargs):
        if kwargs.get("after") == 2 and not release.is_set():
            entered.set()
            assert release.wait(5)
        return original(self, **kwargs)

    monkeypatch.setattr(GovernanceWorkspace, "export_cohort", pause_second_page)
    prepared = jobs.prepare_export(run_ids=["saved"], page_size=2, request_id="prepare")
    identity = prepared["id"]
    jobs.start_export(export_id=identity, request_id="start")
    assert entered.wait(5)
    jobs.cancel_export(export_id=identity, request_id="cancel")
    release.set()
    cancelled = wait_export(jobs, identity, {"cancelled"})
    assert cancelled["content"]["count"] == 4
    retained = jobs.export_page(export_id=identity, index=0)
    jobs.close()
    jobs = ExportJobs(evidence)
    try:
        jobs.start_export(export_id=identity, request_id="resume")
        result = wait_export(jobs, identity, {"completed", "failed"})
        assert result["content"]["status"] == "completed", result
        assert result["content"]["count"] == 5
        assert jobs.export_page(export_id=identity, index=0) == retained
        assert sum(page["count"] for page in result["content"]["pages"]) == 5
    finally:
        jobs.close()


def test_recover_export_preserves_completion_while_acquiring_lease(
    evidence, monkeypatch
):
    writer = ExportJobs(evidence)
    recovering = ExportJobs(evidence)
    original_export = GovernanceWorkspace.export_cohort
    acquire = FileLease.acquire
    entered, release = threading.Event(), threading.Event()

    def pause_worker(self, **kwargs):
        if "after" in kwargs:
            entered.set()
            assert release.wait(5)
        return original_export(self, **kwargs)

    monkeypatch.setattr(GovernanceWorkspace, "export_cohort", pause_worker)
    try:
        prepared = writer.prepare_export(run_ids=["saved"], request_id="prepare")
        identity = prepared["id"]
        writer.start_export(export_id=identity, request_id="start")
        assert entered.wait(5)
        assert writer.get_export(export_id=identity)["content"]["status"] == "running"

        def finish_writer_before_acquire(path):
            release.set()
            wait_export(writer, identity, {"completed"})
            writer.close()
            return acquire(path)

        monkeypatch.setattr(FileLease, "acquire", finish_writer_before_acquire)
        result = recovering.recover_export(export_id=identity)
        assert result["content"]["status"] == "completed"
        assert result["content"]["cursor"] is None
        assert result["content"]["count"] == 5
        assert result == writer.get_export(export_id=identity)
        assert writer.export_page(export_id=identity, index=0)["count"] == 5
    finally:
        release.set()
        writer.close()
        recovering.close()


def test_export_changed_sources_fail_without_claiming_completeness(evidence):
    jobs = ExportJobs(evidence)
    try:
        prepared = jobs.prepare_export(
            run_ids=["saved"], page_size=2, request_id="prepare"
        )
        with (evidence / "saved.jsonl").open("a") as stream:
            stream.write(json.dumps({"task_id": "late"}) + "\n")
        jobs.start_export(export_id=prepared["id"], request_id="start")
        failed = wait_export(jobs, prepared["id"], {"failed"})
        assert failed["content"]["completeness"] == "partial"
        assert failed["content"]["count"] == 0
    finally:
        jobs.close()
