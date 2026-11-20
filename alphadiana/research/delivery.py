"""Durable action receipts around Core's ID-only callout effect."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import resolve_sources
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.results.review.workspace import ReviewWorkspace


class WorkspaceDelivery(WorkspaceStore):
    def __init__(self, results_dir, *, targets, actor=None):
        super().__init__(results_dir, actor=actor)
        self.targets = targets

    def plan_callout(self, *, destination, sources, request_id):
        if destination not in {t["id"] for t in self.targets.available()}:
            raise ValueError("destination is not configured")
        if not isinstance(sources, list) or not 1 <= len(sources) <= 1000:
            raise ValueError("callout requires 1–1000 checked sources")
        resolve_sources(self.root, sources, max_bytes=8 * 1024 * 1024)

        def action(db):
            identity = uuid4().hex
            body = {
                "id": identity,
                "kind": "webhook",
                "destination": destination,
                "target_sha256": self.targets.fingerprint(destination),
                "event": {"source_ids": sources},
                "attempts": 0,
            }
            db.execute(
                "INSERT INTO deliveries VALUES (?,?,'pending')",
                (identity, contracts.canonical(body)),
            )
            return {**body, "status": "pending", "effect": "preview_only"}

        return self._write(
            request_id,
            {
                "operation": "plan_callout",
                "destination": destination,
                "sources": sources,
            },
            action,
        )

    def plan_asset_webhook(self, *, event_id, destination, request_id):
        if destination not in {target["id"] for target in self.targets.available()}:
            raise ValueError("destination is not configured for this workspace")
        with self._read() as db:
            event = self._object(db, "asset_event", event_id)["content"]
        identity = contracts.digest(["asset-webhook", event_id, destination])
        payload = {
            key: event[key]
            for key in (
                "event_type",
                "asset_id",
                "asset_kind",
                "asset_version",
                "asset_sha256",
            )
        }
        if self.actor and self.actor.profile != "local":
            payload["workspace_id"] = self.actor.workspace_id
        body = {
            "id": identity,
            "kind": "webhook",
            "destination": destination,
            "target_sha256": self.targets.fingerprint(destination),
            "event": payload,
            "attempts": 0,
        }

        def action(db):
            db.execute(
                "INSERT OR IGNORE INTO deliveries VALUES (?,?,'pending')",
                (identity, contracts.canonical(body)),
            )
            return {**body, "status": "pending", "effect": "preview_only"}

        return self._write(
            request_id,
            {
                "operation": "plan_asset_webhook",
                "event_id": event_id,
                "destination": destination,
            },
            action,
        )

    def get_delivery(self, delivery_id):
        if not isinstance(delivery_id, str) or not re.fullmatch(
            r"(?:[0-9a-f]{32}|[0-9a-f]{64})", delivery_id
        ):
            raise FileNotFoundError("delivery is unavailable")
        with self._read() as db:
            row = db.execute(
                "SELECT * FROM deliveries WHERE id=?", (delivery_id,)
            ).fetchone()
        if row is None:
            raise FileNotFoundError("delivery is unavailable")
        return {**json.loads(row["body"]), "status": row["status"]}

    def deliver(self, *, delivery_id, request_id):
        current = self.get_delivery(delivery_id)
        self._check_target(current)
        if self.actor is not None:
            self.actor.require("notify")
        directory = self.directory / "delivery-leases"
        directory.mkdir(exist_ok=True)
        lock_name = contracts.digest(delivery_id)
        try:
            lease = FileLease.acquire(directory / f"{lock_name}.lock")
        except LeaseBusyError:
            return {"id": delivery_id, "status": "in_flight"}
        try:

            def action(db):
                row = db.execute(
                    "SELECT * FROM deliveries WHERE id=?", (delivery_id,)
                ).fetchone()
                if row is None:
                    raise FileNotFoundError("delivery is unavailable")
                body = json.loads(row["body"])
                if row["status"] != "pending" or body["attempts"]:
                    return {"id": delivery_id, "admitted": False}
                body["attempts"] = 1
                db.execute(
                    "UPDATE deliveries SET body=?,status='sending' WHERE id=?",
                    (contracts.canonical(body), delivery_id),
                )
                return {"id": delivery_id, "admitted": True}

            admitted = self._write(
                request_id, {"operation": "deliver", "id": delivery_id}, action
            )
            current = self.get_delivery(delivery_id)
            # Replayed admission receipts never resend an already attempted effect.
            if (
                not admitted["admitted"]
                or current.get("result") is not None
                or current["status"] != "sending"
            ):
                return current
            # A receipt distinguishes this process's fresh transition from a
            # recovered 'sending' row left by an earlier unknown writer.
            with self._read() as db:
                previous = db.execute(
                    "SELECT COUNT(*) FROM events WHERE operation='delivery_effect_started' AND result_digest=?",
                    (contracts.digest(delivery_id),),
                ).fetchone()[0]
                if previous:
                    return {
                        **current,
                        "status": "unknown",
                        "reconciliation_required": True,
                    }
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO events(operation,subject,credential_id,result_digest,created_at) VALUES ('delivery_effect_started',?,?,?,datetime('now'))",
                    (
                        self.actor.subject if self.actor else "local",
                        self.actor.credential_id if self.actor else "local",
                        contracts.digest(delivery_id),
                    ),
                )
                db.commit()
            try:
                if current["kind"] == "inbox":
                    result = {"status": "delivered", "semantics": "local_inbox"}
                elif current["kind"] == "review_draft":
                    refs = current["event"]["source_ids"]
                    queue = ReviewWorkspace(self.root, actor=self.actor).create_queue(
                        name="Alert review",
                        rubric_id=current["destination"],
                        sources=refs,
                        request_id="delivery-queue-" + delivery_id,
                    )
                    result = {
                        "status": "delivered",
                        "queue_id": queue["id"],
                        "semantics": "native_queue_receipt",
                    }
                else:
                    result = self.targets.send(
                        current["destination"], delivery_id, current["event"]
                    )
            except (ValueError, OSError, RuntimeError) as error:
                result = {
                    "status": "unknown",
                    "error_type": type(error).__name__,
                    "semantics": "reconcile_before_retry",
                }
            with self._read() as db:
                db.execute("BEGIN IMMEDIATE")
                body = {k: v for k, v in current.items() if k != "status"}
                body["result"] = result
                db.execute(
                    "UPDATE deliveries SET body=?,status=? WHERE id=?",
                    (contracts.canonical(body), result["status"], delivery_id),
                )
                db.commit()
            return self.get_delivery(delivery_id)
        finally:
            lease.close()

    def reconcile_delivery(self, *, delivery_id, request_id):
        current = self.get_delivery(delivery_id)
        self._check_target(current)
        if current["status"] not in {"unknown", "sending", "failed"}:
            return current
        if current["kind"] == "review_draft":
            # The canonical queue operation uses its original idempotency key.
            refs = current["event"]["source_ids"]
            queue = ReviewWorkspace(self.root, actor=self.actor).create_queue(
                name="Alert review",
                rubric_id=current["destination"],
                sources=refs,
                request_id="delivery-queue-" + delivery_id,
            )
            result = {"status": "delivered", "queue_id": queue["id"]}
        elif current["kind"] == "webhook":
            result = self.targets.reconcile(current["destination"], delivery_id)
        else:
            result = {"status": "delivered", "semantics": "local_inbox"}

        def action(db):
            body = {k: v for k, v in current.items() if k != "status"}
            body["reconciliation"] = result
            db.execute(
                "UPDATE deliveries SET body=?,status=? WHERE id=?",
                (contracts.canonical(body), result["status"], delivery_id),
            )
            return {**body, "status": result["status"]}

        return self._write(
            request_id,
            {"operation": "reconcile_delivery", "id": delivery_id, "receipt": result},
            action,
        )

    def _check_target(self, delivery):
        if delivery["kind"] == "webhook" and delivery.get(
            "target_sha256"
        ) != self.targets.fingerprint(delivery["destination"]):
            raise ValueError(
                "callout destination changed; reconcile its original configuration before delivery"
            )
