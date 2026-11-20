"""Native publication receipts, visibility reconciliation and source boundaries."""

import json

import pytest

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.observation_queue import ObservationQueue


class Target:
    def __init__(self):
        self.rows, self.posts = {}, []
        self.mode, self.page_size, self.bound = "accepted", 100, True
        self.hide, self.empty_cursor = False, False
        self.deletes, self.delay_delete = [], False

    def project(self):
        return {"state": "verified" if self.bound else "rejected"}

    def publish(self, body):
        spans = body["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.posts.append(spans)
        selected = spans[:2] if self.mode == "partial" else spans
        for span in selected:
            attrs = {a["key"]: a["value"] for a in span["attributes"]}
            self.rows[span["spanId"]] = {
                "id": span["spanId"],
                "traceId": span["traceId"],
                "input": attrs["langfuse.observation.input"]["stringValue"],
                "output": attrs["langfuse.observation.output"]["stringValue"],
                "metadata": {
                    "diana_projection_sha256": attrs[
                        "langfuse.observation.metadata.diana_projection_sha256"
                    ]["stringValue"]
                },
            }
        return {"state": self.mode, "visibility": "reconciliation_required"}

    def observations(self, *, trace_id, cursor, **kwargs):
        if self.empty_cursor and cursor is None:
            self.empty_cursor = False
            return {"state": "visible_page", "items": [], "cursor": "empty-start"}
        values = (
            []
            if self.hide
            else [row for row in self.rows.values() if row["traceId"] == trace_id]
        )
        start = 0 if cursor in (None, "empty-start") else int(cursor)
        end = start + min(self.page_size, kwargs.get("limit", 100))
        return {
            "state": "visible_page",
            "items": values[start:end],
            "cursor": str(end) if end < len(values) else None,
        }

    def delete_trace(self, trace_id):
        self.deletes.append(trace_id)
        if not self.delay_delete:
            self.rows = {
                key: row for key, row in self.rows.items() if row["traceId"] != trace_id
            }
        return {"state": "accepted", "visibility": "reconciliation_required"}


class Targets:
    def __init__(self):
        self.backend = Target()
        self.binding = "unchanged"

    def target(self, name, **kwargs):
        assert name == "local"
        return self.backend

    def fingerprint(self, name):
        self.target(name)
        return self.binding

    def projection_policy(self):
        return lambda value: json.loads(
            json.dumps(value).replace("private-target-secret", "<redacted>")
        )


def source(tmp_path, count=3):
    path = tmp_path / "saved.jsonl"
    rows = [
        {
            "task_id": str(i),
            "sample_index": 0,
            "attempt_id": f"attempt-{i}",
            "problem": "Public prompt",
            "predicted": "private-target-secret",
            "ground_truth": "protected-reference",
            "score": 0,
            "correct": False,
        }
        for i in range(count)
    ]
    path.write_bytes(
        b"".join((contracts.canonical(row) + "\n").encode() for row in rows)
    )
    return path


def prepared(tmp_path, count=3):
    path = source(tmp_path, count)
    targets = Targets()
    queue = ObservationQueue(tmp_path, targets=targets)
    result = queue.prepare(
        source={"kind": "run", "id": "saved"}, destination="local", request_id="prepare"
    )
    return path, targets, queue, result["id"]


def collect(queue, identity, request_id="collect"):
    current = queue.stream(stream_id=identity)
    return queue.collect(
        stream_id=identity, expected_version=current["version"], request_id=request_id
    )


def drain(queue, identity):
    for i in range(50):
        state = queue.stream(stream_id=identity)["content"]
        if state["visible"] == state["observations"]:
            return state
        queue.advance(stream_id=identity, request_id=f"drain-{i}")
    raise AssertionError("bounded fixture did not drain")


def test_205_rows_empty_cursor_pages_and_duplicate_receipt_never_change_source(
    tmp_path,
):
    path, targets, queue, identity = prepared(tmp_path, 205)
    before = path.read_bytes()
    for i in range(3):
        collect(queue, identity, str(i))
    state = queue.stream(stream_id=identity)["content"]
    assert state["observations"] == 205 and len(state["batches"]) == 3
    targets.backend.page_size = 37
    targets.backend.empty_cursor = True
    first = queue.advance(stream_id=identity, request_id="send-first")
    assert first["state"] == "preflight_pending"
    assert queue.advance(stream_id=identity, request_id="send-first") == first
    assert len(targets.backend.posts) == 0
    assert (
        queue.advance(stream_id=identity, request_id="complete-preflight")["state"]
        == "accepted"
    )
    state = drain(queue, identity)
    assert state["visible"] == 205 and state["queued_bytes"] == 0
    assert len(targets.backend.posts) == 3 and len(targets.backend.rows) == 205
    assert path.read_bytes() == before
    assert b"protected-reference" not in queue.path.read_bytes()
    assert b"private-target-secret" not in queue.path.read_bytes()
    assert all(
        span["startTimeUnixNano"] == span["endTimeUnixNano"]
        for group in targets.backend.posts
        for span in group
    )


def test_unknown_after_acceptance_reopens_by_query_without_republication(tmp_path):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    targets.backend.mode = "unknown"
    receipt = queue.advance(stream_id=identity, request_id="lost-ack")
    assert receipt["state"] == "unknown"
    reopened = ObservationQueue(tmp_path, targets=targets)
    result = reopened.advance(stream_id=identity, request_id="after-restart")
    assert result["status"] == "visible" and len(targets.backend.posts) == 1
    assert reopened.stream(stream_id=identity)["content"]["visible"] == 3


def test_partial_reconciliation_retries_only_missing_ids_and_preserves_zero(tmp_path):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    targets.backend.mode = "partial"
    queue.advance(stream_id=identity, request_id="partial")
    with pytest.raises(ValueError, match="reconciliation"):
        queue.advance(stream_id=identity, request_id="too-early", retry_missing=True)
    result = queue.reconcile(stream_id=identity, request_id="inspect")
    assert result["visible"] == 2 and result["total"] == 3 and result["scan_complete"]
    assert queue.stream(stream_id=identity)["content"]["visible"] == 2
    targets.backend.mode = "accepted"
    queue.advance(stream_id=identity, request_id="missing-only", retry_missing=True)
    assert [len(spans) for spans in targets.backend.posts] == [3, 1]
    assert (
        queue.reconcile(stream_id=identity, request_id="finished")["status"]
        == "visible"
    )
    assert len(targets.backend.rows) == 3
    assert all(
        json.loads(row["output"])["official_score"]["score"] == 0
        for row in targets.backend.rows.values()
    )


def test_crash_between_remote_commit_and_local_receipt_does_not_replay(
    tmp_path, monkeypatch
):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    write = queue._write

    def crashed(request_id, payload, action):
        if request_id == "crash":
            raise RuntimeError("constructed worker termination")
        return write(request_id, payload, action)

    monkeypatch.setattr(queue, "_write", crashed)
    with pytest.raises(RuntimeError, match="termination"):
        queue.advance(stream_id=identity, request_id="crash")
    reopened = ObservationQueue(tmp_path, targets=targets)
    assert (
        reopened.advance(stream_id=identity, request_id="crash")["status"] == "visible"
    )
    assert len(targets.backend.posts) == 1


@pytest.mark.parametrize("change", ["source", "mask", "destination", "project"])
def test_fresh_source_projection_and_project_binding_checked_before_dispatch(
    tmp_path, change
):
    path, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    if change == "source":
        path.write_bytes(
            path.read_bytes().replace(b"Public prompt", b"Different prompt")
        )
    elif change == "mask":
        queue.mask_factory = lambda: (
            lambda value: json.loads(
                json.dumps(value).replace("Public prompt", "<redacted>")
            )
        )
    elif change == "destination":
        targets.binding = "changed"
    else:
        targets.backend.bound = False
    with pytest.raises((ValueError, ReviewConflict)):
        queue.advance(stream_id=identity, request_id="denied")
    assert not targets.backend.posts


def test_late_committed_results_and_cancelled_native_execution_events_share_queue(
    tmp_path,
):
    path, _targets, queue, identity = prepared(tmp_path, 1)
    collect(queue, identity)
    drain(queue, identity)
    pending = contracts.canonical(
        {"task_id": "late", "predicted": "late result"}
    ).encode()
    with path.open("ab") as output:
        output.write(pending[:10])
    collect(queue, identity, "unfinished")
    assert queue.stream(stream_id=identity)["content"]["pending_tail_bytes"] == 10
    with path.open("ab") as output:
        output.write(pending[10:] + b"\n")
    collect(queue, identity, "late")
    # Separate request IDs cannot reuse the previous drain's receipts.
    queue.advance(stream_id=identity, request_id="late-publish")
    queue.reconcile(stream_id=identity, request_id="late-visible")
    assert queue.stream(stream_id=identity)["content"]["visible"] == 2
    store = WorkspaceStore(tmp_path)
    with store._read() as db:
        db.execute(
            "INSERT INTO executions VALUES (?,?,?,?,?)",
            ("native", "assistant", "{}", "running", 0),
        )
        db.execute(
            "INSERT INTO execution_events VALUES (?,?,?)",
            (
                "native",
                1,
                contracts.canonical(
                    {"kind": "generation_started", "request_id": "physical-1"}
                ),
            ),
        )
        db.commit()
    execution = queue.prepare(
        source={"kind": "execution", "id": "native"},
        destination="local",
        request_id="native",
    )
    collect(queue, execution["id"], "native-first")
    with store._read() as db:
        db.execute(
            "INSERT INTO execution_events VALUES (?,?,?)",
            (
                "native",
                2,
                contracts.canonical(
                    {"kind": "execution_finished", "status": "cancelled"}
                ),
            ),
        )
        db.commit()
    collect(queue, execution["id"], "native-cancel")
    queue.advance(stream_id=execution["id"], request_id="native-send")
    queue.reconcile(stream_id=execution["id"], request_id="native-visible")
    queue.advance(stream_id=execution["id"], request_id="cancel-send")
    queue.reconcile(stream_id=execution["id"], request_id="cancel-visible")
    assert queue.stream(stream_id=execution["id"])["content"]["visible"] == 2


def test_flush_is_bounded_durable_and_quiesced_work_never_dispatches(tmp_path):
    _, targets, queue, identity = prepared(tmp_path, 205)
    for i in range(3):
        collect(queue, identity, f"source-{i}")
    result = queue.flush(stream_id=identity, request_id="bounded", max_steps=1)
    assert result["state"] == "remaining_durable" and result["steps"] == 1
    assert len(targets.backend.posts) == 1
    assert queue.flush(stream_id=identity, request_id="bounded", max_steps=1) == result
    queue.quiesce(stream_id=identity, request_id="pause")
    queue.reconcile(stream_id=identity, request_id="settle-existing")
    queue.flush(stream_id=identity, request_id="paused")
    assert len(targets.backend.posts) == 1
    queue.resume(stream_id=identity, request_id="resume")
    assert (
        queue.flush(stream_id=identity, request_id="finish", max_steps=12)["state"]
        == "flushed"
    )
    assert len(targets.backend.posts) == 3


def test_uncertain_or_unpurged_remote_objects_block_source_retention(tmp_path):
    from alphadiana.services.research.governance import GovernanceWorkspace

    path, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    targets.backend.mode = "unknown"
    queue.advance(stream_id=identity, request_id="uncertain")
    queue.quiesce(stream_id=identity, request_id="pause")
    with pytest.raises(ValueError, match="Reconcile"):
        queue.purge(stream_id=identity, request_id="unsafe")
    governance = GovernanceWorkspace(tmp_path)
    assert governance.retention_preview(run_ids=["saved"])["blockers"]
    queue.reconcile(stream_id=identity, request_id="found-remote")
    targets.backend.delay_delete = True
    queue.purge(stream_id=identity, request_id="delete-once")
    assert (
        queue.purge(stream_id=identity, request_id="not-yet")["content"]["status"]
        == "purging"
    )
    assert governance.retention_preview(run_ids=["saved"])["blockers"]
    targets.backend.rows.clear()
    assert (
        queue.purge(stream_id=identity, request_id="verified-deletion")["content"][
            "status"
        ]
        == "purged"
    )
    assert len(targets.backend.deletes) == 1
    preview = governance.retention_preview(run_ids=["saved"])
    assert not preview["blockers"] and preview["derived_observations"]
    governance.apply_retention(preview=preview, confirm=True, request_id="remove")
    assert not path.exists()
    with pytest.raises(FileNotFoundError):
        queue.stream(stream_id=identity)
    with pytest.raises(FileNotFoundError):
        queue.prepare(
            source={"kind": "run", "id": "saved"},
            destination="local",
            request_id="resurrect",
        )
    assert len(targets.backend.posts) == 1


def test_queue_backpressure_and_large_inline_coverage_are_explicit(tmp_path):
    path, targets, queue, identity = prepared(tmp_path, 1)
    record = json.loads(path.read_text())
    record["predicted"] = "large public output" * 5000
    path.write_text(contracts.canonical(record) + "\n")
    collect(queue, identity)
    queue.advance(stream_id=identity, request_id="large")
    attributes = {
        a["key"]: a["value"] for a in targets.backend.posts[0][0]["attributes"]
    }
    assert (
        len(attributes["langfuse.observation.output"]["stringValue"].encode()) <= 32768
    )
    # The complete source remains available; clipping is only an index projection.
    assert "large public output" * 5000 in path.read_text()
    revision = queue.stream(stream_id=identity)
    with queue._read() as db:
        db.execute("BEGIN IMMEDIATE")
        body = revision["content"]
        body["queued_bytes"] = 16 * 1024 * 1024
        queue._save_object(
            db, "observation_stream", identity, revision["version"], body
        )
        db.commit()
    with path.open("a") as writer:
        writer.write(contracts.canonical({"task_id": "new"}) + "\n")
    with pytest.raises(ValueError, match="backpressure"):
        collect(queue, identity, "bounded")


def test_restored_visible_receipts_can_be_audited_and_missing_index_rebuilt(tmp_path):
    path, targets, queue, identity = prepared(tmp_path)
    original = path.read_bytes()
    collect(queue, identity)
    drain(queue, identity)
    first = set(targets.backend.rows)
    batch = queue.batches(stream_id=identity)[0]["id"]
    targets.backend.rows.clear()
    result = queue.audit(
        stream_id=identity, batch_id=batch, request_id="revalidate-restored-index"
    )
    assert result["visible"] == 0 and result["scan_complete"]
    assert queue.stream(stream_id=identity)["content"]["visible"] == 0
    queue.advance(stream_id=identity, request_id="rebuild-missing", retry_missing=True)
    queue.reconcile(stream_id=identity, request_id="verified-rebuild")
    assert set(targets.backend.rows) == first
    assert path.read_bytes() == original
    assert queue.stream(stream_id=identity)["content"]["visible"] == 3


def test_pending_checkpoint_backup_reopens_without_another_publication(tmp_path):
    from alphacore.storage import LeaseBusyError

    from alphadiana.services.research.governance import GovernanceWorkspace

    native = tmp_path / "native"
    native.mkdir()
    _, targets, queue, identity = prepared(native)
    collect(queue, identity)
    targets.backend.mode = "unknown"
    queue.advance(stream_id=identity, request_id="accepted-without-ack")
    governance = GovernanceWorkspace(native)
    with queue._lease(identity), pytest.raises(LeaseBusyError):
        governance.backup_workspace(run_ids=["saved"], request_id="active-writer")
    snapshot = governance.backup_workspace(
        run_ids=["saved"], request_id="quiescent-cut"
    )
    restored = tmp_path / "restored"
    GovernanceWorkspace.restore_workspace(native / snapshot["path"], restored)
    reopened = ObservationQueue(restored, targets=targets)
    reopened.advance(stream_id=identity, request_id="after-restore")
    assert reopened.stream(stream_id=identity)["content"]["visible"] == 3
    assert len(targets.backend.posts) == 1


def test_restored_pre_dispatch_checkpoint_queries_before_posting(tmp_path):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    with queue._read() as db:
        batch = queue._object(
            db,
            "observation_batch",
            queue.stream(stream_id=identity)["content"]["batches"][0],
        )["content"]
    from alphadiana.services.research.observation_queue import envelope

    targets.backend.publish(envelope([item["span"] for item in batch["observations"]]))
    reopened = ObservationQueue(tmp_path, targets=targets)
    assert (
        reopened.advance(stream_id=identity, request_id="restored-cut")["state"]
        == "visible"
    )
    assert len(targets.backend.posts) == 1


def test_oversized_pages_reduce_to_bounded_visibility_and_failure_requires_audit(
    tmp_path,
):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    queue.advance(stream_id=identity, request_id="publish")
    query = targets.backend.observations
    limits = []

    def oversized(**arguments):
        limits.append(arguments["limit"])
        if arguments["limit"] > 1:
            return {"state": "unavailable", "reason": "oversized_response"}
        return query(**arguments)

    targets.backend.observations = oversized
    drain(queue, identity)
    assert limits[:7] == [100, 50, 25, 12, 6, 3, 1]
    targets.backend.observations = lambda **kwargs: {
        "state": "unavailable",
        "reason": "oversized_response",
    }
    batch_id = queue.stream(stream_id=identity)["content"]["batches"][0]
    queue.audit(stream_id=identity, batch_id=batch_id, request_id="lost-index")
    for i in range(6):
        queue.reconcile(stream_id=identity, request_id=f"size-{i}")
    with pytest.raises(ValueError, match="Recheck"):
        queue.advance(stream_id=identity, request_id="bounded-failure")
    targets.backend.observations = query
    queue.audit(stream_id=identity, batch_id=batch_id, request_id="repaired")
    assert queue.stream(stream_id=identity)["content"]["visible"] == 3
    assert len(targets.backend.posts) == 1


def test_revoked_authority_prevents_all_network_io(tmp_path):
    _, targets, queue, identity = prepared(tmp_path)
    collect(queue, identity)
    queries = []
    targets.backend.project = lambda: queries.append("project") or {"state": "verified"}

    def revoked():
        raise PermissionError("service key revoked")

    queue.validate_actor = revoked
    with pytest.raises(PermissionError, match="revoked"):
        queue.advance(stream_id=identity, request_id="denied")
    assert queries == [] and targets.backend.posts == []


def test_scheduler_drains_before_collecting_full_buffer_and_shutdown_flushes(
    tmp_path, monkeypatch
):
    from alphadiana.services.research.observation_scheduler import ObservationScheduler
    from alphadiana.services.research.scheduler import MonitorScheduler

    monkeypatch.setattr(MonitorScheduler, "_run", lambda self: None)
    scheduler = ObservationScheduler(None, interval=1, actor_provider=lambda: None)
    calls = []
    row = {
        "id": "stream",
        "version": 1,
        "content": {
            "enabled": True,
            "status": "active",
            "queued_bytes": 16 * 1024 * 1024,
        },
    }

    def operation(name, args=None):
        calls.append(name)
        if name == "mirror.streams":
            return [row]
        if name == "mirror.stream":
            return row
        if name == "mirror.batches":
            return [{"status": "accepted"}]
        if name == "mirror.collect":
            raise AssertionError("full buffer must not collect")
        return {}

    scheduler.operation = operation
    scheduler.tick()
    assert calls == [
        "mirror.streams",
        "mirror.batches",
        "mirror.advance",
        "mirror.stream",
    ]
    calls.clear()
    statuses = []
    scheduler._status = statuses.append
    scheduler.finish()
    assert calls == ["mirror.streams", "mirror.flush"]
    assert statuses[0]["remaining_policy"] == "durable_explicit_resume"
    scheduler.close()
