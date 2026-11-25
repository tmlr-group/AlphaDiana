"""Native metrics, alerts and portable state against real saved result files."""

import json
import threading

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review import ReviewConflict, ReviewWorkspace
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.monitoring import MonitoringWorkspace, empty_query


@pytest.fixture
def source(tmp_path):
    store = ResultStore(
        str(tmp_path),
        "saved",
        run_metadata={"scorer_name": "exact_match", "scorer_config": {}},
    )
    for i, score in enumerate((0, 1)):
        store.append(
            BenchmarkTask(f"task-{i}", "Public task", "PRIVATE-SENTINEL"),
            AgentResponse(
                answer="output",
                raw_output="public output",
                wall_time_sec=i * 2,
                token_usage={"prompt_tokens": 0, "completion_tokens": i * 2},
                metadata={"execution_started_at": "2026-11-13T00:00:00+00:00"},
            ),
            ScoreResult(bool(score), score, "PRIVATE-SENTINEL", "output"),
        )
    return tmp_path


def test_canonical_metrics_and_zero_missing_semantics(source):
    workspace = MonitoringWorkspace(source)
    query = empty_query(metric="accuracy", run_ids=["saved"])
    query["aggregation"] = "rate"
    result = workspace.query_metrics(query=query)
    assert result["values"][0]["value"] == 0.5
    assert result["values"][0]["denominator"] == 2
    query = empty_query(metric="output_tokens", run_ids=["saved"])
    result = workspace.query_metrics(query=query)
    assert result["values"][0]["value"] == 1
    assert result["coverage"]["missing"] == 0
    assert "PRIVATE-SENTINEL" not in json.dumps(result)
    query["from_time"], query["to_time"] = (
        "2020-01-01T00:00:00Z",
        "2020-01-02T00:00:00Z",
    )
    result = workspace.query_metrics(query=query)
    assert result["state"] == "no_data" and result["values"] == []


def test_recorded_time_is_never_invented_execution_time(source):
    path = source / "saved.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines()]
    for record in records:
        record["metadata"].pop("execution_started_at")
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    query = empty_query(metric="score", run_ids=["saved"])
    query.update(from_time="2026-01-01T00:00:00Z", to_time="2027-01-01T00:00:00Z")
    result = MonitoringWorkspace(source).query_metrics(query=query)
    assert result["state"] == "no_data" and result["coverage"]["unknown_time"] == 2


def test_dashboard_is_portable_and_query_cancellation_releases_slot(source, tmp_path):
    workspace = MonitoringWorkspace(source)
    query = empty_query(metric="score", run_ids=["saved"])
    content = {
        "schema": "diana.dashboard.v1",
        "name": "Quality",
        "widgets": [{"key": "score", "name": "Score", "query": query, "view": "pulse"}],
        "layout": ["score"],
    }
    first = workspace.save_dashboard(
        dashboard_id="quality", expected_version=0, content=content, request_id="save"
    )
    other = MonitoringWorkspace(tmp_path / "other")
    imported = other.save_dashboard(
        dashboard_id="new-id",
        expected_version=0,
        content=first["content"],
        request_id="import",
    )
    assert imported["content"] == content
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InterruptedError):
        workspace.query_metrics(query=query, cancellation=cancel)
    assert workspace.query_metrics(query=query)["values"][0]["value"] == 0.5


def test_alert_warning_recovery_nodata_and_duplicate_transition(source):
    workspace = MonitoringWorkspace(source)
    query = empty_query(metric="seconds", run_ids=["saved"])
    rule = {
        "name": "Duration",
        "query": query,
        "comparison": "gt",
        "warning": 0.5,
        "alert": 5,
        "window_seconds": 3600,
        "cooldown_seconds": 0,
        "renotify_seconds": 60,
        "no_data": "notify",
        "enabled": True,
        "action": {"type": "inbox", "destination": None},
    }
    workspace.save_alert(
        alert_id="duration", expected_version=0, content=rule, request_id="rule"
    )
    first = workspace.evaluate_alert(
        alert_id="duration",
        version=1,
        window_end="2026-11-13T00:30:00Z",
        request_id="evaluate-1",
    )
    assert first["state"] == "warning" and first["delivery_id"]
    repeated = workspace.evaluate_alert(
        alert_id="duration",
        version=1,
        window_end="2026-11-13T00:30:00Z",
        request_id="evaluate-2",
    )
    assert repeated == first and len(workspace.inbox()) == 1
    second = workspace.evaluate_alert(
        alert_id="duration",
        version=1,
        window_end="2026-11-13T00:31:00Z",
        request_id="evaluate-3",
    )
    assert second["state"] == "warning" and len(workspace.inbox()) == 2
    none = workspace.evaluate_alert(
        alert_id="duration",
        version=1,
        window_end="2026-11-14T00:30:00Z",
        request_id="evaluate-4",
    )
    assert none["state"] == "no_data" and none["value"] is None


def test_public_export_is_paginated_and_bound_to_source_watermark(source):
    workspace = GovernanceWorkspace(source)
    page = workspace.export_cohort(run_ids=["saved"], limit=1)
    assert page["cursor"] == 1 and "PRIVATE-SENTINEL" not in page["content"]
    other = workspace.export_cohort(
        run_ids=["saved"], limit=1, after=page["cursor"], watermark=page["watermark"]
    )
    assert other["cursor"] is None
    with (source / "saved.jsonl").open("a") as stream:
        stream.write(json.dumps({"task_id": "late"}) + "\n")
    with pytest.raises(ReviewConflict):
        workspace.export_cohort(
            run_ids=["saved"], limit=1, after=1, watermark=page["watermark"]
        )


def test_coordinated_backup_restores_cases_assets_and_pending_receipts(
    source, tmp_path
):
    from alphacore.access import AccessStore

    from alphadiana.services.research.assets import AssetWorkspace

    identity = AccessStore(tmp_path / "identities")
    identity.register_workspace("saved", "Saved", source)
    identity.bootstrap("admin", "correct-admin-password", ["saved"])
    token = identity.login("admin", "correct-admin-password")["token"]
    assets = AssetWorkspace(source)
    assets.save_asset(
        asset_id="prompt",
        expected_version=0,
        content={
            "type": "text",
            "name": "P",
            "folder": "",
            "tags": [],
            "template": "Hello",
            "references": {},
            "config": {},
        },
        request_id="asset",
    )
    reviews = ReviewWorkspace(source)
    ref = reviews.observe(run_id="saved")["items"][0]["source"]
    case = reviews.create_case(name="Case", source=ref, request_id="case")
    frozen = reviews.freeze(
        name="Regression",
        members=[{"id": case["id"], "version": 1}],
        request_id="freeze",
    )
    governance = GovernanceWorkspace(source, identity_path=identity.path)
    backup = governance.backup_workspace(run_ids=["saved"], request_id="backup")
    target, target_identity = tmp_path / "restored", tmp_path / "restored-identity"
    result = GovernanceWorkspace.restore_workspace(
        source / backup["path"], target, identity_destination=target_identity
    )
    assert result["state"] == "restored"
    assert ReviewWorkspace(target).frozen(frozen["id"], scoring=True) == reviews.frozen(
        frozen["id"], scoring=True
    )
    assert AssetWorkspace(target).assets()[0]["content"]["template"] == "Hello"
    restored_identity = AccessStore(target_identity)
    assert restored_identity.authenticate(token, "saved").label == "admin"
    assert (target / "saved.jsonl").read_bytes() == (
        source / "saved.jsonl"
    ).read_bytes()
    with pytest.raises(ValueError, match="empty"):
        GovernanceWorkspace.restore_workspace(
            source / backup["path"], target, identity_destination=target_identity
        )


def test_retention_keeps_materialized_frozen_inputs_and_replays_receipt(source):
    reviews = ReviewWorkspace(source)
    ref = reviews.observe(run_id="saved")["items"][0]["source"]
    case = reviews.create_case(name="Case", source=ref, request_id="case")
    frozen = reviews.freeze(
        name="Regression",
        members=[{"id": case["id"], "version": 1}],
        request_id="freeze",
    )
    governance = GovernanceWorkspace(source)
    preview = governance.retention_preview(run_ids=["saved"])
    assert preview["blockers"] == []
    result = governance.apply_retention(
        preview=preview, confirm=True, request_id="delete"
    )
    assert result["state"] == "deleted"
    assert (
        governance.apply_retention(preview=preview, confirm=True, request_id="delete")
        == result
    )
    assert (
        reviews.frozen(frozen["id"], scoring=True)["cases"][0]["ground_truth"]
        == "PRIVATE-SENTINEL"
    )
    with pytest.raises(FileNotFoundError):
        reviews.observe(run_id="saved")
    with pytest.raises(FileNotFoundError):
        ResultStore(str(source), "saved").save_manifest({"resurrected": True})
    assert not (source / "saved.jsonl").exists()


def test_restore_rejects_an_incomplete_inventory_before_creating_a_target(tmp_path):
    bundle = tmp_path / "incomplete.json"
    bundle.write_text(
        json.dumps(
            {
                "manifest": {
                    "schema": "diana.native-backup.v1",
                    "projection": "private",
                    "digests": {},
                    "run_ids": [],
                },
                "files": {},
            }
        )
    )
    target = tmp_path / "new"
    with pytest.raises(ValueError, match="authoritative"):
        GovernanceWorkspace.restore_workspace(bundle, target)
    assert not target.exists()


def test_doctor_distinguishes_native_assistant_from_configured_optional_engines(
    tmp_path,
):
    from alphadiana.services.research.service import ResearchService

    service = ResearchService(tmp_path)
    try:
        offline = service.execute("governance.doctor")
        assert offline["capabilities"]["halo"] == "not_configured"
        assert offline["capabilities"]["langfuse_gateway"] == "not_configured"
        assert service.capabilities()["provider_protocols"] == [
            "openai_chat_completions"
        ]
        service.engine_status = lambda: {
            "ready": False,
            "features": {"halo": "configured_beta", "gateway": "disabled"},
        }
        configured = service.execute("governance.doctor")
        assert configured["capabilities"]["halo"] == "configured_beta"
        assert configured["capabilities"]["langfuse_gateway"] == "disabled"
        assert (
            configured["capabilities"]["native_assistant"] == "explicit_budget_required"
        )
        assert configured["engine"]["ready"] is False
    finally:
        service.close()


def test_cooldown_defers_transition_and_ignored_nodata_keeps_recovery(
    source, monkeypatch
):
    workspace = MonitoringWorkspace(source)
    rule = {
        "name": "Quality",
        "query": empty_query(metric="score", run_ids=["saved"]),
        "comparison": "gt",
        "warning": 1,
        "alert": 3,
        "window_seconds": 60,
        "cooldown_seconds": 60,
        "renotify_seconds": 0,
        "no_data": "ignore",
        "enabled": True,
        "action": {"type": "inbox", "destination": None},
    }
    workspace.save_alert(
        alert_id="quality", expected_version=0, content=rule, request_id="save-cooldown"
    )
    values = iter([2, 4, 4, None, 0])

    def query(**kwargs):
        value = next(values)
        return {
            "values": [] if value is None else [{"value": value}],
            "snapshot_sha256": str(value),
            "coverage": {},
            "sources": [],
            "truncated": False,
        }

    monkeypatch.setattr(workspace, "query_metrics", query)

    def evaluate(second):
        return workspace.evaluate_alert(
            alert_id="quality",
            version=1,
            window_end=f"2026-11-13T00:{second // 60:02}:{second % 60:02}Z",
            request_id=f"window-{second}",
        )

    assert evaluate(0)["delivery_id"]
    assert not evaluate(30)["delivery_id"]
    assert evaluate(61)["delivery_id"]
    assert not evaluate(90)["delivery_id"]
    recovered = evaluate(122)
    assert recovered["state"] == "healthy" and recovered["delivery_id"]
    assert len(workspace.inbox()) == 3
