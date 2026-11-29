"""Native indexing, saved receipts and schema upgrades through ResearchService."""

import json

from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.service import ResearchService


def test_index_replays_reads_and_restores_retained_rows(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    record = {
        "task_id": "one",
        "sample_index": 0,
        "predicted": "public output",
        "ground_truth": "protected answer",
    }
    (root / "saved.jsonl").write_text(json.dumps(record) + "\n")
    service = ResearchService(root)
    try:
        stream = service.execute(
            "mirror.prepare",
            {
                "source": {"kind": "run", "id": "saved"},
                "destination": "workspace",
                "request_id": "prepare",
            },
        )
        args = {"stream_id": stream["id"]}
        service.execute(
            "mirror.collect",
            {**args, "expected_version": stream["version"], "request_id": "collect"},
        )
        flush = service.execute("mirror.flush", {**args, "request_id": "flush"})
        assert service.execute("mirror.flush", {**args, "request_id": "flush"}) == flush
        page = service.execute("observation.query", args)
        assert len(page["items"]) == 1 and page["cursor"] is None
        assert "public output" in page["items"][0]["output"]
        assert "protected answer" not in page["items"][0]["output"]
    finally:
        service.close()
    governance = GovernanceWorkspace(root)
    backup = governance.backup_workspace(run_ids=["saved"], request_id="backup")
    destination = tmp_path / "recovered"
    governance.restore_workspace(root / backup["path"], destination)
    restored = ResearchService(destination)
    try:
        assert restored.execute("observation.query", args) == page
        restored.execute("mirror.quiesce", {**args, "request_id": "pause"})
        for attempt in range(2):
            restored.execute("mirror.purge", {**args, "request_id": f"purge-{attempt}"})
        assert restored.execute("observation.query", args)["items"] == []
        assert (destination / "saved.jsonl").is_file()
    finally:
        restored.close()


def test_schema_two_upgrades_without_removing_legacy_receipts(tmp_path):
    store = GovernanceWorkspace(tmp_path)
    store._write("retained", {"operation": "fixture"}, lambda db: {"state": "retained"})
    with store._read() as db, db:
        db.execute("DROP TABLE observation_index_entries")
        db.execute("PRAGMA user_version=2")
    reopened = GovernanceWorkspace(tmp_path)
    assert reopened.doctor()["schema_version"] == 3
    assert reopened.retained_receipt("retained", {"operation": "fixture"}) == {
        "state": "retained"
    }


def test_preexisting_stream_stays_readable_and_new_stream_uses_native_target(tmp_path):
    (tmp_path / "saved.jsonl").write_text('{"task_id":"one","predicted":"public"}\n')
    source = {"kind": "run", "id": "saved"}
    store = GovernanceWorkspace(tmp_path)
    legacy_id = "b" * 32
    legacy = {
        "source": source,
        "destination": "old-destination",
        "status": "active",
        "enabled": True,
        "target_sha256": "old-binding",
        "batches": [],
    }
    store._write(
        "old-receipt",
        {"operation": "fixture"},
        lambda db: store._save_object(db, "observation_stream", legacy_id, 0, legacy),
    )
    service = ResearchService(tmp_path)
    try:
        native = service.execute(
            "mirror.prepare",
            {"source": source, "destination": "workspace", "request_id": "reindex"},
        )
        by_id = {row["id"]: row for row in service.execute("mirror.streams")}
        assert by_id[legacy_id]["archived"] and by_id[legacy_id]["content"] == legacy
        assert not by_id[native["id"]]["archived"]
    finally:
        service.close()
