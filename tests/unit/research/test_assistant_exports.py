"""Protected evidence inputs, validated citations and resumable public exports."""

import json
import threading
import time

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.research.assistant import complete_assistant
from alphadiana.research.exports import ExportJobs
from alphadiana.research.governance import GovernanceWorkspace
from alphadiana.research.service import ResearchService
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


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
