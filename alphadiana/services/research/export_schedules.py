"""Explicit export schedules, one pending window each, using existing export jobs."""

from __future__ import annotations

import json
import time

from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.publications import ExportPublications


class ExportSchedules(WorkspaceStore):
    def __init__(self, results_dir, *, exports, targets, actor=None, clock=time.time):
        super().__init__(results_dir, actor=actor)
        self.exports, self.targets, self.clock = exports, targets, clock
        self.publications = ExportPublications(
            results_dir, exports=exports, targets=targets, actor=actor
        )

    def schedules(self):
        return self.objects("export_schedule")

    def save_schedule(self, *, schedule_id, expected_version, content, request_id):
        contracts.text(schedule_id, "schedule id")
        if (
            len(schedule_id) > 100
            or not isinstance(content, dict)
            or set(content)
            != {"run_ids", "page_size", "interval_seconds", "destination", "enabled"}
        ):
            raise ValueError("invalid export schedule")
        if (
            not isinstance(content["run_ids"], list)
            or not 1 <= len(content["run_ids"]) <= 50
            or not all(isinstance(v, str) and v for v in content["run_ids"])
            or len(set(content["run_ids"])) != len(content["run_ids"])
            or type(content["page_size"]) is not int
            or not 1 <= content["page_size"] <= 1000
            or type(content["interval_seconds"]) is not int
            or not 60 <= content["interval_seconds"] <= 86400
            or type(content["enabled"]) is not bool
        ):
            raise ValueError(
                "export schedule requires bounded runs, page size and interval"
            )
        fingerprint = self.targets.fingerprint(content["destination"])

        def action(db):
            active = db.execute(
                "SELECT body FROM objects WHERE kind='export_schedule_cursor' AND id=? ORDER BY version DESC LIMIT 1",
                (schedule_id,),
            ).fetchone()
            if active:
                state = json.loads(active["body"])
                proposed = contracts.digest(
                    {k: v for k, v in content.items() if k != "enabled"}
                )
                if (
                    state["status"] not in {"completed", "failed"}
                    and state["configuration_sha256"] != proposed
                ):
                    raise ReviewConflict(
                        "cancel or finish the active window before changing schedule inputs"
                    )
            count = db.execute(
                "SELECT COUNT(DISTINCT id) FROM objects WHERE kind='export_schedule'"
            ).fetchone()[0]
            if not expected_version and count >= 100:
                raise ValueError("workspace supports at most 100 export schedules")
            return self._save_object(
                db,
                "export_schedule",
                schedule_id,
                expected_version,
                {
                    **content,
                    "schema": "diana.export-schedule.v1",
                    "target_sha256": fingerprint,
                    "window_policy": "finish_active_then_current_no_backfill",
                },
            )

        return self._write(
            request_id,
            {
                "operation": "save_export_schedule",
                "id": schedule_id,
                "expected_version": expected_version,
                "content": content,
            },
            action,
        )

    def schedule_status(self):
        return self.objects("export_schedule_cursor")

    def cancel_window(self, *, schedule_id, request_id, expected_window=None):
        payload = {
            "operation": "cancel_export_window",
            "schedule_id": schedule_id,
            "expected_window": expected_window,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        current = next(
            (r for r in self.schedule_status() if r["id"] == schedule_id), None
        )
        if current is None:
            raise FileNotFoundError("schedule has no active window")
        directory = self.directory / "export-schedule-leases"
        directory.mkdir(exist_ok=True)
        try:
            lease = FileLease.acquire(
                directory / (contracts.digest(schedule_id) + ".lock")
            )
        except LeaseBusyError:
            raise ReviewConflict("schedule is advancing; retry cancellation") from None
        try:
            # Reload under the same lease used by tick.
            current = next(r for r in self.schedule_status() if r["id"] == schedule_id)
            body = current["content"]
            if expected_window is not None and body["window"] != expected_window:
                raise ReviewConflict("schedule window changed")
            self.exports.cancel_export(
                export_id=body["export_id"],
                request_id=request_id + ":export",
                actor=self.actor,
            )
            if body["publication_id"]:
                self.publications.cancel_publication(
                    publication_id=body["publication_id"],
                    request_id=request_id + ":publication",
                )
            body.update(status="failed", failure="window_cancelled")
            result = self._save_cursor(schedule_id, body)
            return self._write(request_id, payload, lambda db: result)
        finally:
            lease.close()

    def tick(self, *, limit=4, cancellation=None):
        """One bounded step per enabled schedule; no implicit historical catch-up."""
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("schedule tick limit must be in [1,10]")
        results = []
        active = [r for r in self.schedules() if r["content"]["enabled"]]
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind='export_poll' AND id='current' ORDER BY version DESC LIMIT 1"
            ).fetchone()
            offset = json.loads(row["body"])["offset"] if row else 0
            offset = offset % len(active) if active else 0
            selected = (active[offset:] + active[:offset])[:limit]
            next_poll = {
                "offset": (offset + len(selected)) % len(active) if active else 0
            }
            if row is None or row["body"] != contracts.canonical(next_poll):
                self._save_object(
                    db,
                    "export_poll",
                    "current",
                    row["version"] if row else 0,
                    next_poll,
                )
            db.commit()
        for definition in selected:
            if cancellation is not None and cancellation.is_set():
                break
            identity = contracts.digest(definition["id"])
            directory = self.directory / "export-schedule-leases"
            directory.mkdir(exist_ok=True)
            try:
                lease = FileLease.acquire(directory / (identity + ".lock"))
            except LeaseBusyError:
                results.append({"schedule_id": definition["id"], "status": "busy"})
                continue
            try:
                results.append(self._tick_one(definition))
            except (ValueError, OSError, RuntimeError) as error:
                # Do not publish server URLs/keys or source bytes through errors.
                results.append(
                    {
                        "schedule_id": definition["id"],
                        "status": "error",
                        "error_type": type(error).__name__,
                    }
                )
            finally:
                lease.close()
        return {"schedules": results, "autostart": False}

    def _tick_one(self, definition):
        schedule_id, config = definition["id"], definition["content"]
        configuration_sha256 = contracts.digest(
            {
                k: config[k]
                for k in ("run_ids", "page_size", "interval_seconds", "destination")
            }
        )
        if self.targets.fingerprint(config["destination"]) != config["target_sha256"]:
            raise ReviewConflict(
                "scheduled destination changed; save a new schedule revision"
            )
        window = (
            int(self.clock() // config["interval_seconds"]) * config["interval_seconds"]
        )
        cursor = next(
            (r for r in self.schedule_status() if r["id"] == schedule_id), None
        )
        previous = cursor["content"] if cursor else None
        active = previous and previous["status"] not in {"completed", "failed"}
        if active and previous["configuration_sha256"] != configuration_sha256:
            # A changed definition cannot silently dispatch under older authority.
            raise ReviewConflict(
                "finish or cancel the active export before changing its schedule"
            )
        if not active:
            if (
                previous
                and previous["window"] >= window
                and previous["configuration_sha256"] == configuration_sha256
            ):
                return {"schedule_id": schedule_id, **previous}
            key = contracts.digest([schedule_id, definition["sha256"], window])
            export = self.exports.prepare_export(
                run_ids=config["run_ids"],
                page_size=config["page_size"],
                request_id="scheduled-export-" + key,
                actor=self.actor,
            )
            body = {
                "definition_sha256": definition["sha256"],
                "window": window,
                "configuration_sha256": configuration_sha256,
                "export_id": export["id"],
                "publication_id": None,
                "status": "materializing",
                "skipped_windows": max(
                    0, (window - previous["window"]) // config["interval_seconds"] - 1
                )
                if previous
                else 0,
            }
            cursor = self._save_cursor(schedule_id, body)
        body = cursor["content"]
        export = self.exports.recover_export(
            export_id=body["export_id"], actor=self.actor
        )
        status = export["content"]["status"]
        if status in {"failed", "cancelled"}:
            body.update(status="failed", failure="source_export_" + status)
        elif status != "completed":
            if status == "paused":
                self.exports.start_export(
                    export_id=body["export_id"],
                    request_id="scheduled-start-"
                    + contracts.digest(
                        [schedule_id, body["window"], export["version"]]
                    ),
                    actor=self.actor,
                )
            body["status"] = "materializing"
        else:
            if body["publication_id"] is None:
                publication = self.publications.prepare_publication(
                    export_id=body["export_id"],
                    destination=config["destination"],
                    request_id="scheduled-publication-"
                    + contracts.digest(
                        [schedule_id, body["window"], definition["sha256"]]
                    ),
                )
                body["publication_id"] = publication["id"]
            publication = self.publications.publication(
                publication_id=body["publication_id"]
            )
            if publication["content"]["status"] in {"cancelled", "failed"}:
                body.update(
                    status="failed",
                    failure="publication_" + publication["content"]["status"],
                )
            else:
                advanced = self.publications.advance_publication(
                    publication_id=body["publication_id"],
                    request_id="scheduled-object-"
                    + contracts.digest(
                        [body["publication_id"], publication["version"]]
                    ),
                )
                body["status"] = (
                    "completed"
                    if advanced["content"]["status"] == "completed"
                    else "publishing"
                )
        result = self._save_cursor(schedule_id, body)
        return {"schedule_id": schedule_id, **result["content"]}

    def _save_cursor(self, identity, body):
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind='export_schedule_cursor' AND id=? ORDER BY version DESC LIMIT 1",
                (identity,),
            ).fetchone()
            if row is not None and row["body"] == contracts.canonical(body):
                db.rollback()
                return self._object(db, "export_schedule_cursor", identity)
            result = self._save_object(
                db,
                "export_schedule_cursor",
                identity,
                row["version"] if row else 0,
                body,
            )
            db.commit()
            return result
