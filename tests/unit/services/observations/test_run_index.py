"""Committed live prefixes, checked pagination and offline source rebuilds."""

import json

import pytest

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.services.observations.run_index import ObservationIndex


def records(count, start=0):
    return [
        {
            "task_id": f"task-{i:04d}",
            "sample_index": 0,
            "attempt_id": f"attempt-{i}",
            "score": i % 2,
            "correct": bool(i % 2),
            "score_status": "scored",
            "problem": "Public prompt",
            "raw_output": "Authorization: Bearer credential-sentinel",
            "ground_truth": "protected-gold",
            "predicted": f"Public output {i}",
        }
        for i in range(start, start + count)
    ]


def encoded(values):
    return b"".join((contracts.canonical(row) + "\n").encode() for row in values)


def drain(index, run="live", rebuild=False):
    receipts = []
    while True:
        status = index.status(run_id=run)
        if receipts and status["lag_bytes"] == 0:
            return receipts
        result = index.step(
            run_id=run,
            expected_version=status["version"],
            request_id=f"step-{run}-{status['version']}-{rebuild}",
            rebuild=rebuild,
        )
        receipts.append(result)
        rebuild = False


def test_live_committed_tail_receipt_replay_and_more_than_100_rows(tmp_path):
    path = tmp_path / "live.jsonl"
    pending = contracts.canonical(records(1, 205)[0]).encode()
    path.write_bytes(encoded(records(205)) + pending[:40])
    index = ObservationIndex(tmp_path)
    first = index.step(run_id="live", expected_version=0, request_id="first")
    assert first["content"]["count"] == 100
    assert index.step(run_id="live", expected_version=0, request_id="first") == first
    assert index.status(run_id="live")["lag_bytes"] > 0
    drain(index)
    status = index.status(run_id="live")
    assert status["state"] == "pending_tail"
    assert status["indexed_rows"] == 205
    assert status["pending_tail_bytes"] == 40
    first_page = index.query(run_id="live", limit=100)
    assert first_page["total"] == 205
    with path.open("ab") as stream:
        stream.write(pending[40:] + b"\n" + encoded(records(4, 206)))
    drain(index)
    assert index.query(run_id="live")["total"] == 210
    rest = index.query(run_id="live", cursor=first_page["cursor"], limit=100)
    tail = index.query(run_id="live", cursor=rest["cursor"], limit=100)
    assert rest["total"] == tail["total"] == 205
    assert (
        len(
            {
                item["source"]["line"]
                for page in [first_page, rest, tail]
                for item in page["items"]
            }
        )
        == 205
    )
    assert not tail["cursor"]
    assert index.status(run_id="live")["state"] == "caught_up"
    assert index.step(run_id="live", expected_version=0, request_id="first") == first


def test_offline_rebuild_and_source_change_reject_stale_links_and_cursors(tmp_path):
    path = tmp_path / "live.jsonl"
    original = encoded(records(105))
    path.write_bytes(original)
    index = ObservationIndex(tmp_path)
    drain(index)
    page = index.query(run_id="live", limit=100)
    reopened = ObservationIndex(tmp_path)
    drain(reopened, rebuild=True)
    assert path.read_bytes() == original
    assert reopened.query(run_id="live")["total"] == 105
    with pytest.raises(ReviewConflict, match="changed"):
        reopened.query(run_id="live", cursor=page["cursor"])
    path.write_bytes(encoded(records(3, 300)))
    assert reopened.status(run_id="live")["state"] == "source_changed"
    with pytest.raises(ReviewConflict, match="rebuild"):
        reopened.query(run_id="live")
    drain(reopened)
    updated = reopened.query(run_id="live")
    assert updated["total"] == 3
    assert updated["items"][0]["task_id"] == "task-0300"


def test_typed_filters_saved_views_and_public_search_admission(tmp_path):
    path = tmp_path / "live.jsonl"
    path.write_bytes(encoded(records(110)))
    index = ObservationIndex(tmp_path)
    drain(index)
    for private in ["credential-sentinel", "protected-gold"]:
        assert index.query(run_id="live", search=private)["total"] == 0
        assert private.encode() not in index.path.read_bytes()
    query = {
        "filters": [{"field": "score", "op": "eq", "value": 0}],
        "sort": "task_id",
        "descending": True,
    }
    zero = index.query(run_id="live", **query)
    assert zero["total"] == 55
    assert zero["items"][0]["official_score"]["score"] == 0
    assert zero["items"][0]["task_id"] == "task-0108"
    saved = index.save_view(
        view_id="failures",
        name="Failures",
        run_id="live",
        query=query,
        expected_version=0,
        request_id="save-view",
    )
    assert index.views() == [saved]
    with pytest.raises(ValueError, match="field"):
        index.query(
            run_id="live",
            filters=[{"field": "ground_truth", "op": "eq", "value": "private"}],
        )
    with pytest.raises(ValueError, match="numeric"):
        index.query(
            run_id="live", filters=[{"field": "score", "op": "eq", "value": False}]
        )
    with pytest.raises(ReviewConflict):
        index.query(run_id="live", cursor=zero["cursor"], search="different")


def test_large_content_search_coverage_and_fresh_mask_policy(tmp_path):
    values = records(2)
    values[0]["predicted"] = "visible" + "x" * 80000 + "outside-admission"
    values[1]["predicted"] = "revoked-secret"
    (tmp_path / "live.jsonl").write_bytes(encoded(values))
    index = ObservationIndex(tmp_path)
    drain(index)
    first = index.query(run_id="live", limit=1)
    assert first["items"][0]["search_truncated"]
    assert index.query(run_id="live", search="outside-admission")["total"] == 0
    index.mask = lambda value: json.loads(
        json.dumps(value).replace("revoked-secret", "<masked>")
    )
    assert index.query(run_id="live", search="revoked-secret")["total"] == 0
    with pytest.raises(ReviewConflict, match="projection"):
        index.query(run_id="live", cursor=first["cursor"], limit=1)


def test_backup_reopens_index_and_retention_removes_projection_without_resurrection(
    tmp_path,
):
    from alphadiana.services.research.governance import GovernanceWorkspace

    root = tmp_path / "source"
    root.mkdir()
    (root / "live.jsonl").write_bytes(encoded(records(6)))
    index = ObservationIndex(root)
    drain(index)
    expected = index.query(run_id="live")
    governance = GovernanceWorkspace(root)
    backup = governance.backup_workspace(run_ids=["live"], request_id="backup")
    target = tmp_path / "restored"
    GovernanceWorkspace.restore_workspace(root / backup["path"], target)
    assert ObservationIndex(target).query(run_id="live") == expected
    preview = governance.retention_preview(run_ids=["live"])
    assert preview["derived_index"]
    assert not preview["blockers"]
    deleted = governance.apply_retention(
        preview=preview, confirm=True, request_id="retention"
    )
    assert deleted["state"] == "deleted"
    assert (
        governance.apply_retention(
            preview=preview, confirm=True, request_id="retention"
        )
        == deleted
    )
    with index._read() as db:
        assert not index.retention_objects(db, ["live"])
    with pytest.raises(FileNotFoundError):
        index.query(run_id="live")
    with pytest.raises(FileNotFoundError):
        index.step(run_id="live", expected_version=0, request_id="resurrect")
