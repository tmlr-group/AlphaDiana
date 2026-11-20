"""Opt-in bounded live indexing through the same scoped operation contract."""

from __future__ import annotations

from uuid import uuid4

from alphadiana.services.research.scheduler import MonitorScheduler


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
        active = [row for row in streams if row["content"]["status"] != "purged"]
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
                if row["content"]["enabled"] and row["content"]["status"] == "active"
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
