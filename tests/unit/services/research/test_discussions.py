"""Source comments keep identity, parentage, projections and immutable reviews."""

import json

import pytest
from alphacore.access import ROLE_SCOPES, Principal

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review import ReviewConflict
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.service import ResearchService


def test_thread_replies_reactions_mentions_and_assignment_use_one_source(tmp_path):
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public task", "PRIVATE-GOLD"),
        AgentResponse(answer="output", raw_output="Public output"),
        ScoreResult(False, 0, "PRIVATE-GOLD", "output"),
    )
    actors = {
        role: Principal(
            role, role, "one", role, ROLE_SCOPES[role], role + "-credential"
        )
        for role in ["viewer", "reviewer", "editor", "admin"]
    }
    service = ResearchService(
        tmp_path,
        workspace_id="one",
        local_mode=False,
        people_provider=lambda actor: [
            {"subject": person.subject, "username": person.label, "role": person.role}
            for person in actors.values()
        ],
    )

    def call(op, args=None, role="reviewer"):
        return service.execute(op, args, actor=actors[role])

    try:
        source = call("observe", {"run_id": "saved"})["items"][0]["source"]
        before = (tmp_path / "saved.jsonl").read_bytes()
        thread = call(
            "discussion.create",
            {
                "source": source,
                "title": "Review this output",
                "assignee": "reviewer",
                "request_id": "thread",
            },
        )
        args = {
            "thread_id": thread["id"],
            "body": "Check this quote",
            "anchor": {"field": "raw_output", "start": 0, "end": 6, "quote": "Public"},
            "mentions": ["editor"],
            "request_id": "comment",
        }
        comment = call("discussion.reply", args)
        assert call("discussion.reply", args) == comment
        reply = call(
            "discussion.reply",
            {
                "thread_id": thread["id"],
                "body": "Acknowledged",
                "parent_id": comment["id"],
                "request_id": "reply",
            },
            role="editor",
        )
        reaction = call(
            "discussion.react",
            {
                "thread_id": thread["id"],
                "comment_id": reply["id"],
                "emoji": "👍",
                "active": True,
                "expected_version": 0,
                "request_id": "react",
            },
        )
        assert reaction["content"]["author"]["subject"] == "reviewer"
        state = call("discussion.get", {"thread_id": thread["id"]}, role="viewer")
        assert (
            len(state["comments"]) == 2
            and state["comments"][1]["content"]["parent_id"] == comment["id"]
        )
        assert state["comments"][0]["content"]["mentions"][0]["subject"] == "editor"
        assert call("inbox.list")[0]["recipient"] == "editor"
        with pytest.raises(Exception, match="permission"):
            call(
                "discussion.reply",
                {
                    "thread_id": thread["id"],
                    "body": "Forbidden",
                    "request_id": "forbidden",
                },
                role="viewer",
            )
        with pytest.raises(ValueError, match="eligible"):
            call(
                "discussion.update",
                {
                    "thread_id": thread["id"],
                    "expected_version": 1,
                    "status": "open",
                    "assignee": "viewer",
                    "request_id": "assign-viewer",
                },
                role="editor",
            )
        updated = call(
            "discussion.update",
            {
                "thread_id": thread["id"],
                "expected_version": 1,
                "status": "resolved",
                "assignee": "reviewer",
                "request_id": "resolve",
            },
        )
        assert updated["content"]["status"] == "resolved"
        with pytest.raises(ReviewConflict, match="resolved"):
            call(
                "discussion.reply",
                {
                    "thread_id": thread["id"],
                    "body": "Late comment",
                    "request_id": "late",
                },
            )
        assert (tmp_path / "saved.jsonl").read_bytes() == before
        assert "PRIVATE-GOLD" not in json.dumps(state)
    finally:
        service.close()


def test_masked_comment_projection_and_changed_source_refuse_retarget(tmp_path):
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public task", "private"),
        AgentResponse(answer="output", raw_output="Public output"),
        ScoreResult(False, 0, "private", "output"),
    )
    service = ResearchService(tmp_path)
    try:
        source = service.execute("observe", {"run_id": "saved"})["items"][0]["source"]
        thread = service.execute(
            "discussion.create",
            {"source": source, "title": "Review", "request_id": "thread"},
        )
        comment = service.execute(
            "discussion.reply",
            {
                "thread_id": thread["id"],
                "body": "Authorization: Bearer PRIVATE-COMMENT-KEY",
                "request_id": "comment",
            },
        )
        assert (
            "PRIVATE-COMMENT-KEY" not in json.dumps(comment)
            and comment["projection"]["masked"]
        )
        record = json.loads((tmp_path / "saved.jsonl").read_text())
        record["raw_output"] = "Changed output"
        (tmp_path / "saved.jsonl").write_text(json.dumps(record) + "\n")
        with pytest.raises(ReviewConflict):
            service.execute(
                "discussion.reply",
                {
                    "thread_id": thread["id"],
                    "body": "Cannot retarget",
                    "request_id": "stale",
                },
            )
        state = service.execute("discussion.get", {"thread_id": thread["id"]})
        assert (
            state["thread"]["content"]["source"] == source
            and len(state["comments"]) == 1
        )
        assert "PRIVATE-COMMENT-KEY" not in json.dumps(state)
    finally:
        service.close()
