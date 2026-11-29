"""Real local immutable storage, partial acknowledgements and scheduled recovery."""

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from alphacore.access import ROLE_SCOPES, AccessDenied, AccessStore, Principal
from alphacore.objectstores import ObjectStoreTargets

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.export_schedules import ExportSchedules
from alphadiana.services.research.exports import ExportJobs
from alphadiana.services.research.governance import GovernanceWorkspace
from alphadiana.services.research.publications import ExportPublications
from alphadiana.services.research.schedulers import ExportScheduler
from alphadiana.services.research.service import ResearchService


@pytest.fixture
def objects():
    state = {"objects": {}, "puts": [], "drop": False, "fail": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            assert self.headers["Authorization"] == "Bearer EXPORT-AUTH-SECRET"
            value = state["objects"].get(self.path)
            self.send_response(404 if value is None else 200)
            if value is not None:
                self.send_header("Content-Length", str(len(value)))
                self.send_header("X-Diana-SHA256", hashlib.sha256(value).hexdigest())
            self.end_headers()

        def do_PUT(self):
            assert self.headers["Authorization"] == "Bearer EXPORT-AUTH-SECRET"
            assert self.headers["If-None-Match"] == "*"
            value = self.rfile.read(int(self.headers["Content-Length"]))
            assert hashlib.sha256(value).hexdigest() == self.headers["X-Diana-SHA256"]
            state["puts"].append(self.path)
            if state["fail"]:
                self.send_error(503)
                return
            exists = self.path in state["objects"]
            state["objects"].setdefault(self.path, value)
            if state["drop"]:
                state["drop"] = False
                self.close_connection = True
                return
            self.send_response(412 if exists else 201)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    targets = ObjectStoreTargets(
        {
            "archive": {
                "url": f"http://127.0.0.1:{server.server_port}/objects",
                "credential_ref": "EXPORT_KEY",
            }
        },
        resolve_credential=lambda _: "EXPORT-AUTH-SECRET",
    )
    yield targets, state
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def evidence(tmp_path):
    store = ResultStore(str(tmp_path), "saved")
    for i in range(5):
        store.append(
            BenchmarkTask(f"task-{i}", "Public question", "PRIVATE-GOLD"),
            AgentResponse(answer="Output", raw_output="Public EXPORT-AUTH-SECRET"),
            ScoreResult(False, 0, "PRIVATE-GOLD", "Output"),
        )
    return tmp_path


def wait_export(jobs, identity):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = jobs.get_export(export_id=identity)
        if state["content"]["status"] not in {"queued", "running", "paused"}:
            return state
        time.sleep(0.01)
    pytest.fail("local export did not complete")


def test_partial_upload_restart_cancel_resume_and_manifest(evidence, objects):
    targets, receiver = objects
    service = ResearchService(evidence, object_targets=targets)
    try:
        prepared = service.execute(
            "export.prepare",
            {"run_ids": ["saved"], "page_size": 2, "request_id": "prepare"},
        )
        service.execute(
            "export.start", {"export_id": prepared["id"], "request_id": "start"}
        )
        assert (
            wait_export(service.exports, prepared["id"])["content"]["status"]
            == "completed"
        )
        publication = service.execute(
            "export.publish_prepare",
            {
                "export_id": prepared["id"],
                "destination": "archive",
                "request_id": "publication",
            },
        )
        identity = publication["id"]
        receiver["drop"] = True
        unknown = service.execute(
            "export.publish_step",
            {"publication_id": identity, "request_id": "lost-ack"},
        )
        assert unknown["content"]["status"] == "unknown"
        assert unknown["content"]["next_object"] == 0
        assert (
            service.execute(
                "export.publish_step",
                {"publication_id": identity, "request_id": "lost-ack"},
            )
            == unknown
        )
        assert len(receiver["puts"]) == 1
    finally:
        service.close()
    service = ResearchService(evidence, object_targets=targets)
    try:
        verified = service.execute(
            "export.publish_step",
            {"publication_id": identity, "request_id": "reconcile"},
        )
        assert verified["content"]["next_object"] == 1
        assert verified["content"]["last_result"]["reused"]
        service.execute(
            "export.publish_cancel",
            {"publication_id": identity, "request_id": "cancel"},
        )
        with pytest.raises(ValueError, match="explicit resume"):
            service.execute(
                "export.publish_step",
                {"publication_id": identity, "request_id": "blocked"},
            )
        # Source expiry after fixed public pages were materialized does not
        # invalidate their immutable admitted bytes.
        (evidence / "saved.jsonl").unlink()
        for i in range(3):
            completed = service.execute(
                "export.publish_step",
                {
                    "publication_id": identity,
                    "request_id": f"resume-{i}",
                    "resume": True,
                },
            )
        assert completed["content"]["status"] == "completed"
        assert (
            completed["content"]["completeness"] == "verified_selected_source_snapshot"
        )
        assert len(receiver["puts"]) == 4
        assert len(set(receiver["puts"])) == 4
        manifest = json.loads(
            next(
                value
                for key, value in receiver["objects"].items()
                if key.endswith("manifest.json")
            )
        )
        assert manifest["total"] == 5 and len(manifest["objects"]) == 3
        assert manifest["late_event_policy"] == "changed_sources_require_new_export"
        for entry in manifest["objects"]:
            value = receiver["objects"]["/objects/" + entry["key"]]
            assert hashlib.sha256(value).hexdigest() == entry["sha256"]
            assert len(value) == entry["bytes"]
        assert all(
            sentinel not in b"".join(receiver["objects"].values()).decode()
            for sentinel in ["PRIVATE-GOLD", "EXPORT-AUTH-SECRET"]
        )
    finally:
        service.close()


def test_schedules_fixed_window_fairness_cancel_and_new_window(evidence, objects):
    targets, receiver = objects
    jobs = ExportJobs(evidence, mask_factory=lambda: targets.mask)
    clock = [120.0]
    schedules = ExportSchedules(
        evidence, exports=jobs, targets=targets, clock=lambda: clock[0]
    )
    config = {
        "run_ids": ["saved"],
        "page_size": 2,
        "interval_seconds": 60,
        "destination": "archive",
        "enabled": True,
    }
    try:
        for name in ["first", "second"]:
            schedules.save_schedule(
                schedule_id=name,
                expected_version=0,
                content=config,
                request_id="save-" + name,
            )
        first = schedules.tick(limit=1)["schedules"][0]
        second = schedules.tick(limit=1)["schedules"][0]
        assert [first["schedule_id"], second["schedule_id"]] == ["first", "second"]
        with pytest.raises(ReviewConflict, match="active window"):
            schedules.save_schedule(
                schedule_id="first",
                expected_version=1,
                content={**config, "page_size": 1},
                request_id="change-active",
            )
        wait_export(jobs, first["export_id"])
        wait_export(jobs, second["export_id"])
        for _ in range(4):
            result = schedules.tick()
        assert all(row["status"] == "completed" for row in result["schedules"])
        before = len(receiver["puts"])
        assert all(
            row["status"] == "completed" for row in schedules.tick()["schedules"]
        )
        assert len(receiver["puts"]) == before
        # An offline interval is explicit; stale historical windows are not
        # silently claimed as exported or backfilled.
        clock[0] = 300
        next_window = schedules.tick()["schedules"]
        assert all(
            row["window"] == 300 and row["skipped_windows"] == 2 for row in next_window
        )
        schedules.cancel_window(schedule_id="first", request_id="cancel-window")
        revised = schedules.save_schedule(
            schedule_id="first",
            expected_version=1,
            content={**config, "page_size": 1, "enabled": False},
            request_id="revise-cancelled",
        )
        assert revised["version"] == 2
    finally:
        jobs.close()


def test_scope_and_destination_change_reject_before_upload(evidence, objects):
    targets, receiver = objects
    service = ResearchService(evidence, object_targets=targets)
    try:
        actor = Principal(
            "viewer", "Viewer", "local", "viewer", ROLE_SCOPES["viewer"], "viewer-key"
        )
        for operation in [
            "export.schedule_tick",
            "export.publish_prepare",
            "export.schedule_save",
            "export.targets",
        ]:
            with pytest.raises(AccessDenied):
                service.execute(operation, {}, actor=actor)
        export = service.exports.prepare_export(run_ids=["saved"], request_id="prepare")
        service.exports.start_export(export_id=export["id"], request_id="start")
        wait_export(service.exports, export["id"])
        publications = ExportPublications(
            evidence, exports=service.exports, targets=targets
        )
        saved = publications.prepare_publication(
            export_id=export["id"], destination="archive", request_id="publication"
        )
        targets.targets["archive"]["url"] += "/changed"
        with pytest.raises(ReviewConflict, match="destination changed"):
            publications.advance_publication(
                publication_id=saved["id"], request_id="step"
            )
        assert not receiver["puts"]
        assert service.execute("export.scheduler_status")["autostart"] is False
    finally:
        service.close()


def test_backup_restores_page_digests_and_pending_publication_without_dispatch(
    evidence, objects, tmp_path
):
    targets, receiver = objects
    service = ResearchService(evidence, object_targets=targets)
    try:
        export = service.execute(
            "export.prepare",
            {"run_ids": ["saved"], "page_size": 2, "request_id": "prepare"},
        )
        service.execute(
            "export.start", {"export_id": export["id"], "request_id": "start"}
        )
        wait_export(service.exports, export["id"])
        publication = service.execute(
            "export.publish_prepare",
            {
                "export_id": export["id"],
                "destination": "archive",
                "request_id": "publication",
            },
        )
        partial = service.execute(
            "export.publish_step",
            {"publication_id": publication["id"], "request_id": "first-object"},
        )
        assert partial["content"]["next_object"] == 1
        backup = service.execute(
            "backup.create", {"run_ids": ["saved"], "request_id": "backup"}
        )
        bundle = service.execute("backup.download", {"backup_id": backup["id"]})
        assert sum("/page-" in name for name in bundle["files"]) == 3
        original_page = service.exports.export_page(export_id=export["id"], index=0)
    finally:
        service.close()
    source = tmp_path / "snapshot.json"
    source.write_text(json.dumps(bundle))
    restored_root = tmp_path / "restored"
    GovernanceWorkspace.restore_workspace(source, restored_root)
    assert len(receiver["puts"]) == 1
    restored = ResearchService(restored_root, object_targets=targets)
    try:
        assert (
            restored.execute(
                "export.publish_get", {"publication_id": publication["id"]}
            )
            == partial
        )
        assert (
            restored.exports.export_page(export_id=export["id"], index=0)
            == original_page
        )
        for i in range(3):
            result = restored.execute(
                "export.publish_step",
                {"publication_id": publication["id"], "request_id": f"remaining-{i}"},
            )
        assert result["content"]["status"] == "completed"
        assert len(receiver["puts"]) == 4
    finally:
        restored.close()


def test_unacknowledged_page_and_failed_storage_never_claim_completeness(
    evidence, objects
):
    targets, receiver = objects
    jobs = ExportJobs(evidence, mask_factory=lambda: targets.projection_policy())
    try:
        export = jobs.prepare_export(run_ids=["saved"], request_id="prepare")
        jobs.start_export(export_id=export["id"], request_id="start")
        wait_export(jobs, export["id"])
        publications = ExportPublications(evidence, exports=jobs, targets=targets)
        publication = publications.prepare_publication(
            export_id=export["id"], destination="archive", request_id="publication"
        )
        receiver["fail"] = True
        failed = publications.advance_publication(
            publication_id=publication["id"], request_id="failed-page"
        )
        assert failed["content"]["status"] == "failed"
        assert (
            failed["content"]["next_object"] == 0
            and failed["content"]["completeness"] == "partial"
        )
        assert not receiver["objects"]
        receiver["fail"] = False
        assert (
            publications.advance_publication(
                publication_id=publication["id"], request_id="retry-page"
            )["content"]["next_object"]
            == 1
        )
    finally:
        jobs.close()


def test_retention_blocks_active_exports_and_prevents_later_republication(
    evidence, objects
):
    targets, receiver = objects
    service = ResearchService(evidence, object_targets=targets)
    try:
        prepared = service.execute(
            "export.prepare", {"run_ids": ["saved"], "request_id": "prepare"}
        )
        service.execute(
            "export.start", {"export_id": prepared["id"], "request_id": "start"}
        )
        wait_export(service.exports, prepared["id"])
        publication = service.execute(
            "export.publish_prepare",
            {
                "export_id": prepared["id"],
                "destination": "archive",
                "request_id": "publication",
            },
        )
        preview = service.execute("retention.preview", {"run_ids": ["saved"]})
        assert any(b.get("id") == publication["id"] for b in preview["blockers"])
        service.execute(
            "export.publish_cancel",
            {"publication_id": publication["id"], "request_id": "cancel"},
        )
        allowed = service.execute("retention.preview", {"run_ids": ["saved"]})
        assert not allowed["blockers"]
        service.execute(
            "retention.apply",
            {"preview": allowed, "confirm": True, "request_id": "delete"},
        )
        with pytest.raises(FileNotFoundError, match="deleted"):
            service.execute(
                "export.publish_step",
                {
                    "publication_id": publication["id"],
                    "request_id": "resume-after-delete",
                    "resume": True,
                },
            )
        assert not receiver["puts"]
    finally:
        service.close()


def test_polling_revalidates_service_key_and_preserves_attribution(
    evidence, objects, tmp_path
):
    targets, receiver = objects
    authority = AccessStore(tmp_path / "identity")
    authority.register_workspace("alpha", "Alpha", evidence)
    authority.bootstrap("admin", "correct-admin-password", ["alpha"])
    admin = authority.authenticate(
        authority.login("admin", "correct-admin-password")["token"], "alpha"
    )
    key = authority.create_key(admin, scopes=["read", "manage"])
    service = ResearchService(
        evidence, workspace_id="alpha", local_mode=False, object_targets=targets
    )
    # The same tick invoked by the opt-in worker uses a fresh authority lookup.
    poller = ExportScheduler.__new__(ExportScheduler)
    poller.service = service
    poller.actor_provider = lambda: authority.authenticate(key["token"], "alpha")
    poller._stop = threading.Event()
    try:
        service.execute(
            "export.schedule_save",
            {
                "schedule_id": "hourly",
                "expected_version": 0,
                "content": {
                    "run_ids": ["saved"],
                    "page_size": 100,
                    "interval_seconds": 3600,
                    "destination": "archive",
                    "enabled": True,
                },
                "request_id": "save",
            },
            actor=admin,
        )
        initial = poller.tick()
        identity = initial["schedules"][0]["export_id"]
        wait_export(service.exports, identity)
        authority.revoke(admin, credential_id=key["credential_id"])
        with pytest.raises(AccessDenied):
            poller.tick()
        assert not receiver["puts"]
        history = service.execute("history.list", actor=admin)["items"]
        assert any(row["credential_id"] == key["credential_id"] for row in history)
        assert (
            service.exports.get_export(export_id=identity)["content"]["status"]
            == "completed"
        )
    finally:
        service.close()


def test_invalid_polling_profile_fails_before_starting_workers(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid profile constructed a runtime worker")

    monkeypatch.setattr("alphadiana.services.research.service.NativeExecutions", forbidden)
    with pytest.raises(ValueError, match="interval"):
        ResearchService(tmp_path, monitor_interval=30, export_interval=-1)
    with pytest.raises(ValueError, match="fresh service-principal"):
        ResearchService(tmp_path, local_mode=False, export_interval=30)
