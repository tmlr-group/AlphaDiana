"""Explicitly enabled alert polling over the same scoped operation owner."""

from __future__ import annotations

import threading
from datetime import datetime, timezone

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
