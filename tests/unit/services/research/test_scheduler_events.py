"""Opt-in alert polling and publication events keep canonical delivery receipts."""

import time
from datetime import datetime, timezone

from alphacore.access import AccessDenied
from alphacore.callouts import CalloutTargets

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.monitoring import empty_query
from alphadiana.services.research.service import ResearchService


def test_optional_monitor_reuses_query_rule_and_local_inbox_receipt(tmp_path):
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public", "private"),
        AgentResponse(
            answer="output",
            wall_time_sec=3,
            metadata={"execution_started_at": datetime.now(timezone.utc).isoformat()},
        ),
        ScoreResult(False, 0, "private", "output"),
    )
    service = ResearchService(tmp_path, monitor_interval=0.1, deliver_alerts=True)
    try:
        service.execute(
            "alert.save",
            {
                "alert_id": "duration",
                "expected_version": 0,
                "content": {
                    "name": "Duration",
                    "query": empty_query(metric="seconds", run_ids=["saved"]),
                    "comparison": "gt",
                    "warning": 1,
                    "alert": 2,
                    "window_seconds": 3600,
                    "cooldown_seconds": 300,
                    "renotify_seconds": 0,
                    "no_data": "notify",
                    "enabled": True,
                    "action": {"type": "inbox", "destination": None},
                },
                "request_id": "rule",
            },
        )
        until = time.monotonic() + 5
        while time.monotonic() < until:
            notices = service.execute("inbox.list")
            if notices and notices[0]["status"] == "delivered":
                break
            time.sleep(0.02)
        assert len(notices) == 1 and notices[0]["status"] == "delivered"
        assert service.monitor_status()["state"] == "healthy"
        time.sleep(0.2)
        assert len(service.execute("inbox.list")) == 1
    finally:
        service.close()


def test_default_monitor_is_disabled_and_expired_service_authority_cannot_send(
    tmp_path,
):
    service = ResearchService(tmp_path)
    try:
        assert service.monitor_status() == {"state": "disabled", "autostart": False}
    finally:
        service.close()

    def denied():
        raise AccessDenied("expired fixture")

    service = ResearchService(
        tmp_path,
        local_mode=False,
        monitor_interval=0.05,
        monitor_actor_provider=denied,
        deliver_alerts=True,
    )
    try:
        until = time.monotonic() + 3
        while time.monotonic() < until:
            if service.monitor_status().get("state") == "error":
                break
            time.sleep(0.02)
        assert service.monitor_status()["error_type"] == "AccessDenied"
        assert service.runtime.objects("monitor_status")
    finally:
        service.close()


def test_asset_publication_and_label_webhook_preview_are_transactional(tmp_path):
    targets = CalloutTargets(
        {
            "local": {
                "url": "http://127.0.0.1:9999/events",
                "receipt_url": None,
                "credential_ref": None,
            }
        }
    )
    service = ResearchService(tmp_path, targets=targets)
    try:
        payload = {
            "asset_id": "prompt",
            "expected_version": 0,
            "content": {
                "type": "text",
                "name": "Prompt",
                "folder": "",
                "tags": [],
                "template": "Public {{task}}",
                "references": {},
                "config": {},
            },
            "request_id": "prompt",
        }
        service.execute("assets.save", payload)
        service.execute("assets.save", payload)
        assert len(service.execute("assets.events")) == 1
        service.execute(
            "labels.move",
            {
                "kind": "prompt",
                "asset_id": "prompt",
                "label": "production",
                "version": 1,
                "expected_version": 0,
                "protected": False,
                "request_id": "promote",
            },
        )
        events = service.execute("assets.events")
        assert len(events) == 2
        event = next(e for e in events if e["content"]["event_type"] == "label_moved")
        planned = service.execute(
            "assets.webhook_plan",
            {"event_id": event["id"], "destination": "local", "request_id": "plan"},
        )
        again = service.execute(
            "assets.webhook_plan",
            {
                "event_id": event["id"],
                "destination": "local",
                "request_id": "plan-again",
            },
        )
        assert planned["id"] == again["id"] and planned["effect"] == "preview_only"
        assert planned["event"]["asset_sha256"] and "template" not in planned["event"]
        assert len(service.execute("inbox.list")) == 1
    finally:
        service.close()
