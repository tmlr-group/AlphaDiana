"""Background polling for research alerts, exports, evaluations and observations."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from uuid import uuid4

from alphadiana.results.review import contracts


class MonitorScheduler:
    def __init__(
        self,
        service,
        *,
        interval,
        actor_provider,
        deliver=False,
        status_kind="monitor_status",
        name="diana-monitor",
    ):
        if type(interval) not in {int, float} or not 0 < interval <= 3600:
            raise ValueError("monitor interval must be in (0,3600] seconds")
        self.service, self.interval, self.actor_provider, self.deliver = (
            service,
            interval,
            actor_provider,
            deliver,
        )
        self._stop = threading.Event()
        self.status_kind = status_kind
        self._cursor = 0
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def tick(self):
        actor = self.actor_provider()
        actor.require("read")
        actor.require("notify")
        now = datetime.now(timezone.utc)
        cut = datetime.fromtimestamp(
            int(now.timestamp() // self.interval) * self.interval, timezone.utc
        ).isoformat()
        rules = self.service.execute("alert.list", actor=actor)
        evaluated = 0
        active = [rule for rule in rules if rule["content"]["enabled"]]
        selected = (active[self._cursor :] + active[: self._cursor])[:20]
        self._cursor = (self._cursor + len(selected)) % len(active) if active else 0
        for rule in selected:
            if self._stop.is_set() or not rule["content"]["enabled"]:
                continue
            identity = contracts.digest([rule["id"], rule["version"], cut])
            result = self.service.execute(
                "alert.evaluate",
                {
                    "alert_id": rule["id"],
                    "version": rule["version"],
                    "window_end": cut,
                    "request_id": "monitor-window-" + identity,
                },
                actor=actor,
                cancellation=self._stop,
            )
            evaluated += 1
            if self.deliver and result["delivery_id"]:
                self.service.execute(
                    "delivery.send",
                    {
                        "delivery_id": result["delivery_id"],
                        "request_id": "monitor-delivery-" + result["delivery_id"],
                    },
                    actor=actor,
                )
        return {
            "state": "partial" if len(selected) < len(active) else "healthy",
            "rules_total": len(active),
            "evaluated": evaluated,
            "delivery_enabled": self.deliver,
        }

    def _status(self, value):
        store = self.service.runtime
        with store._read() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind=? AND id='current' ORDER BY version DESC LIMIT 1",
                (self.status_kind,),
            ).fetchone()
            if row is None or row["body"] != contracts.canonical(value):
                store._save_object(
                    db, self.status_kind, "current", row["version"] if row else 0, value
                )
            db.commit()

    def _run(self):
        while not self._stop.is_set():
            try:
                self._status(self.tick())
            except Exception as error:  # noqa: BLE001 - retain the bounded worker's health without losing ownership.
                self._status(
                    {
                        "state": "error",
                        "error_type": type(error).__name__,
                        "delivery_enabled": self.deliver,
                    }
                )
            self._stop.wait(self.interval)

    def close(self):
        self._stop.set()
        self._thread.join()


class ExportScheduler(MonitorScheduler):
    """Opt-in polling; resolve current service authority before every batch."""

    def __init__(self, service, *, interval, actor_provider):
        super().__init__(
            service,
            interval=interval,
            actor_provider=actor_provider,
            status_kind="export_scheduler_status",
            name="diana-exports",
        )

    def tick(self):
        actor = self.actor_provider()
        actor.require("manage")
        return self.service.execute(
            "export.schedule_tick", actor=actor, cancellation=self._stop
        )


class EvaluationScheduler(MonitorScheduler):
    """Opt-in evaluator polling reuses durable evaluation and execution admission."""

    def __init__(self, service, *, interval, actor_provider):
        super().__init__(
            service,
            interval=interval,
            actor_provider=actor_provider,
            status_kind="evaluation_scheduler_status",
            name="diana-evaluations",
        )

    def tick(self):
        actor = self.actor_provider()
        actor.require("read")
        actor.require("experiment")
        return self.service.execute("evaluation.tick", actor=actor)


class ObservationScheduler(MonitorScheduler):
    def __init__(self, service, *, interval, actor_provider):
        super().__init__(
            service,
            interval=interval,
            actor_provider=actor_provider,
            status_kind="observation_scheduler_status",
            name="diana-observations",
        )

    def operation(self, name, arguments=None):
        actor = self.actor_provider()
        actor.require("read")
        actor.require("manage")
        return self.service.execute(name, arguments, actor=actor)

    def tick(self):
        streams = self.operation("mirror.streams")
        active = [
            row
            for row in streams
            if not row.get("archived") and row["content"]["status"] != "purged"
        ]
        selected = (active[self._cursor :] + active[: self._cursor])[:2]
        self._cursor = (self._cursor + len(selected)) % len(active) if active else 0
        processed, errors = 0, []
        for row in selected:
            if self._stop.is_set():
                break
            body = row["content"]
            request = uuid4().hex
            if body["status"] == "purging":
                self.operation(
                    "mirror.purge", {"stream_id": row["id"], "request_id": request}
                )
            else:
                batches = self.operation("mirror.batches", {"stream_id": row["id"]})
                pending = next(
                    (batch for batch in batches if batch["status"] != "visible"), None
                )
                if pending and (body["enabled"] or pending["status"] != "queued"):
                    try:
                        self.operation(
                            "mirror.advance",
                            {
                                "stream_id": row["id"],
                                "request_id": "advance-" + request,
                            },
                        )
                    except PermissionError:
                        raise
                    except (ValueError, OSError, RuntimeError) as error:
                        errors.append(
                            {"stream_id": row["id"], "error_type": type(error).__name__}
                        )
                if body["enabled"]:
                    latest = self.operation("mirror.stream", {"stream_id": row["id"]})
                    if latest["content"]["queued_bytes"] < 14 * 1024 * 1024:
                        self.operation(
                            "mirror.collect",
                            {
                                "stream_id": row["id"],
                                "expected_version": latest["version"],
                                "request_id": "collect-" + request,
                            },
                        )
            processed += 1
        return {
            "state": "partial" if errors or len(selected) < len(active) else "healthy",
            "streams_total": len(active),
            "processed": processed,
            "automatic_retry": False,
            "errors": errors,
        }

    def finish(self):
        """Writers have stopped; persist a final cut and flush two bounded streams."""
        try:
            streams = self.operation("mirror.streams")
            selected = [
                row
                for row in streams
                if not row.get("archived")
                and row["content"]["enabled"]
                and row["content"]["status"] == "active"
            ][:2]
            errors = []
            for row in selected:
                request = uuid4().hex
                if row["content"]["queued_bytes"] < 14 * 1024 * 1024:
                    try:
                        self.operation(
                            "mirror.collect",
                            {
                                "stream_id": row["id"],
                                "expected_version": row["version"],
                                "request_id": "shutdown-source-" + request,
                            },
                        )
                    except PermissionError:
                        raise
                    except (ValueError, OSError, RuntimeError) as error:
                        errors.append(type(error).__name__)
                self.operation(
                    "mirror.flush",
                    {
                        "stream_id": row["id"],
                        "request_id": "shutdown-flush-" + request,
                        "max_steps": 2,
                        "seconds": 3,
                    },
                )
            self._status(
                {
                    "state": "closed_with_pending" if errors else "closed",
                    "errors": errors,
                    "shutdown_streams": len(selected),
                    "remaining_policy": "durable_explicit_resume",
                }
            )
        except Exception as error:  # noqa: BLE001 -- shutdown cannot bypass a revoked key or authorize a replay.
            self._status(
                {
                    "state": "closed_with_pending",
                    "error_type": type(error).__name__,
                    "remaining_policy": "durable_explicit_resume",
                }
            )
