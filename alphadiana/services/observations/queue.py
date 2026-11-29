"""Durable bounded indexing of committed native observation sources."""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from alphacore.trace_encoding import envelope
from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.observations.sources import (
    project,
    public_observation,
    source_bytes,
    source_contract,
)
from alphadiana.services.observations.store import (
    DESTINATION,
    FINGERPRINT,
    SERVICE_NAME,
)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


class ObservationQueue(WorkspaceStore):
    def __init__(
        self,
        results_dir,
        *,
        targets,
        actor=None,
        mask_factory=None,
        deadline=None,
        validate_actor=None,
    ):
        super().__init__(results_dir, actor=actor)
        self.targets, self.mask_factory = (
            targets,
            mask_factory or (lambda: lambda value: value),
        )
        self.deadline = deadline
        self.validate_actor = validate_actor or (lambda: None)

    def _mask(self):
        public, private = self.mask_factory(), self.targets.projection_policy()
        return lambda value: private(public(value))

    def _stream(self, db, stream_id):
        if not isinstance(stream_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", stream_id
        ):
            raise FileNotFoundError("Observation stream is unavailable")
        return self._object(db, "observation_stream", stream_id)

    def _lease(self, stream_id):
        with self._read() as db:
            self._stream(db, stream_id)
        directory = self.directory / "observation-leases"
        directory.mkdir(exist_ok=True)
        try:
            return FileLease.acquire(directory / (stream_id + ".lock"))
        except LeaseBusyError:
            raise ReviewConflict("Observation stream has an active writer") from None

    def stream(self, *, stream_id):
        with self._read() as db:
            return self._stream(db, stream_id)

    def streams(self):
        streams = self.objects("observation_stream")
        for row in streams:
            row["archived"] = row["content"]["target_sha256"] != FINGERPRINT
        return streams

    def resume(self, *, stream_id, request_id):
        from alphadiana.services.observations.lifecycle import resume

        return resume(self, stream_id=stream_id, request_id=request_id)

    def flush(self, *, stream_id, request_id, max_steps=6, seconds=10):
        from alphadiana.services.observations.lifecycle import flush

        return flush(
            self,
            stream_id=stream_id,
            request_id=request_id,
            max_steps=max_steps,
            seconds=seconds,
        )

    def purge(self, *, stream_id, request_id, retry_delete=False):
        from alphadiana.services.observations.lifecycle import purge

        return purge(
            self, stream_id=stream_id, request_id=request_id, retry_delete=retry_delete
        )

    def audit(self, *, stream_id, batch_id, request_id):
        """Revalidate a saved visibility receipt after engine recovery/index loss."""
        payload = {
            "operation": "mirror.audit",
            "stream_id": stream_id,
            "batch_id": batch_id,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        with self._lease(stream_id):

            def admit(db):
                stream = self._stream(db, stream_id)
                body = stream["content"]
                if body["status"] != "active" or batch_id not in body["batches"]:
                    raise ValueError("Audit requires an active stream's own batch")
                row = self._object(db, "observation_batch", batch_id)
                batch = row["content"]
                if batch["status"] == "visible":
                    body["queued_bytes"] += batch["bytes"]
                if body["queued_bytes"] > 16 * 1024 * 1024:
                    raise ValueError("Drain pending observation batches before audit")
                body["visible"] -= len(batch["seen"])
                batch.update(
                    status="awaiting_visibility",
                    seen=[],
                    cursor=None,
                    page_count=0,
                    page_size=100,
                    scan_complete=False,
                )
                self._save_object(
                    db, "observation_batch", batch_id, row["version"], batch
                )
                self._save_object(
                    db, "observation_stream", stream_id, stream["version"], body
                )
                return {"batch_id": batch_id}

            self._write(
                "mirror-audit-admit-" + contracts.digest(request_id), payload, admit
            )
            return self._reconcile(stream_id, batch_id, request_id, payload)

    @staticmethod
    def retention_state(db, run_ids):
        from alphadiana.services.observations.lifecycle import retention_state

        return retention_state(db, run_ids)

    def query(self, *, stream_id, cursor=None, limit=50):
        stream = self.stream(stream_id=stream_id)["content"]
        if self.targets.fingerprint(stream["destination"]) != stream["target_sha256"]:
            raise ReviewConflict("Observation destination binding changed")
        return self._mask()(
            self.targets.target(stream["destination"]).observations(
                trace_id=stream["trace_id"], cursor=cursor, limit=limit
            )
        )

    def batches(self, *, stream_id):
        with self._read() as db:
            stream = self._stream(db, stream_id)["content"]
            return [
                {
                    key: value
                    for key, value in self._object(db, "observation_batch", identity)[
                        "content"
                    ].items()
                    if key != "observations"
                }
                for identity in stream["batches"]
            ]

    def prepare(self, *, source, destination, request_id):
        try:
            lease = FileLease.acquire(self.directory / "observation-admission.lock")
        except LeaseBusyError:
            raise ReviewConflict(
                "Observation admission is held by a workspace snapshot"
            ) from None
        with lease:
            return self._prepare(
                source=source, destination=destination, request_id=request_id
            )

    def _prepare(self, *, source, destination, request_id):
        source = source_contract(source)
        source_bytes(self, source)
        fingerprint = self.targets.fingerprint(destination)
        payload = {
            "operation": "mirror.prepare",
            "source": source,
            "destination": destination,
        }

        def action(db):
            # Recheck tombstones/source under the admission transaction.
            source_bytes(self, source)
            for row in db.execute(
                "SELECT id FROM objects WHERE kind='observation_stream' GROUP BY id"
            ):
                existing = self._stream(db, row["id"])
                body = existing["content"]
                if body["source"] == source and body["status"] != "purged":
                    if body["target_sha256"] == fingerprint:
                        return existing
                    if destination != DESTINATION or fingerprint != FINGERPRINT:
                        raise ReviewConflict(
                            "Source already has another observation destination"
                        )
            identity = uuid4().hex
            body = {
                "schema": "diana.observation-stream.v1",
                "source": source,
                "destination": destination,
                "target_sha256": fingerprint,
                "trace_id": contracts.digest(
                    [self.actor.workspace_id if self.actor else "local", identity]
                )[:32],
                "enabled": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": "active",
                "offset": 0,
                "line": 0,
                "prefix_sha256": _sha(b""),
                "batches": [],
                "queued_bytes": 0,
                "observations": 0,
                "visible": 0,
                "job_completion": "independent",
            }
            return self._save_object(db, "observation_stream", identity, 0, body)

        return self._write(request_id, payload, action)

    def collect(self, *, stream_id, expected_version, request_id, batch_size=100):
        if type(batch_size) is not int or not 1 <= batch_size <= 100:
            raise ValueError("Observation batches require 1–100 records")
        if type(expected_version) is not int or expected_version < 1:
            raise ValueError(
                "Observation collection requires its current integer version"
            )
        payload = {
            "operation": "mirror.collect",
            "stream_id": stream_id,
            "expected_version": expected_version,
            "batch_size": batch_size,
        }
        with self._lease(stream_id):

            def action(db):
                current = self._stream(db, stream_id)
                if current["version"] != expected_version:
                    raise ReviewConflict("Observation stream changed")
                state = current["content"]
                if not state["enabled"] or state["status"] != "active":
                    raise ValueError("Observation stream is quiesced")
                if (
                    self.targets.fingerprint(state["destination"])
                    != state["target_sha256"]
                ):
                    raise ReviewConflict("Observation destination binding changed")
                content = source_bytes(self, state["source"])
                if _sha(content[: state["offset"]]) != state["prefix_sha256"]:
                    raise ReviewConflict(
                        "Observation source changed; quiesce and reconcile before rebuilding"
                    )
                end, items, mask = content.rfind(b"\n") + 1, [], self._mask()
                stamp = time.time_ns()
                start, line = state["offset"], state["line"]
                while start < end and len(items) < batch_size:
                    stop = content.index(b"\n", start) + 1
                    raw = content[start:stop]
                    if len(raw) > 4 * 1024 * 1024:
                        raise ValueError("Observation source row exceeds 4 MiB")
                    if raw.strip():
                        item = project(
                            state["source"],
                            line + 1,
                            json.loads(raw),
                            mask=mask,
                            trace_id=state["trace_id"],
                            stamp_ns=stamp,
                        )
                        try:
                            envelope(
                                [row["span"] for row in [*items, item]],
                                service_name=SERVICE_NAME,
                            )
                        except ValueError:
                            if not items:
                                raise
                            break
                        items.append(item)
                    start, line = stop, line + 1
                if items:
                    size = len(contracts.canonical(items).encode())
                    if (
                        state["queued_bytes"] + size > 16 * 1024 * 1024
                        or state["observations"] + len(items) > 100000
                    ):
                        raise ValueError(
                            "Observation queue backpressure: drain its 16 MiB/100000-record admission"
                        )
                    batch_id = uuid4().hex
                    cut = datetime.fromtimestamp(stamp / 1e9, timezone.utc)
                    batch = {
                        "id": batch_id,
                        "stream_id": stream_id,
                        "status": "queued",
                        "observations": items,
                        "bytes": size,
                        "attempts": 0,
                        "seen": [],
                        "cursor": None,
                        "scan_complete": False,
                        "page_count": 0,
                        "from_time": (cut - timedelta(seconds=1)).isoformat(),
                        "to_time": (cut + timedelta(seconds=1)).isoformat(),
                    }
                    self._save_object(db, "observation_batch", batch_id, 0, batch)
                    state["batches"].append(batch_id)
                    state["queued_bytes"] += size
                    state["observations"] += len(items)
                latest = source_bytes(self, state["source"])
                if not latest.startswith(content):
                    raise ReviewConflict(
                        "Observation source changed during queue admission"
                    )
                state.update(
                    offset=start,
                    line=line,
                    prefix_sha256=_sha(content[:start]),
                    source_bytes=len(content),
                    pending_tail_bytes=len(content) - end,
                    lag_bytes=end - start,
                )
                return self._save_object(
                    db, "observation_stream", stream_id, current["version"], state
                )

            return self._write(request_id, payload, action)

    def quiesce(self, *, stream_id, request_id):
        def action(db):
            current = self._stream(db, stream_id)
            body = current["content"]
            body["enabled"] = False
            return self._save_object(
                db, "observation_stream", stream_id, current["version"], body
            )

        return self._write(
            request_id, {"operation": "mirror.quiesce", "stream_id": stream_id}, action
        )

    def _pending(self, db, stream):
        for identity in stream["batches"]:
            batch = self._object(db, "observation_batch", identity)
            if batch["content"]["status"] != "visible":
                return batch
        return None

    def _target(self, stream):
        self.validate_actor()
        if self.targets.fingerprint(stream["destination"]) != stream["target_sha256"]:
            raise ReviewConflict("Observation destination binding changed")
        remaining = (
            5 if self.deadline is None else min(5, self.deadline - time.monotonic())
        )
        if remaining <= 0:
            raise TimeoutError("Observation flush deadline expired")
        return self.targets.target(stream["destination"], timeout=remaining)

    def _fresh(self, stream, batch):
        content = source_bytes(self, stream["source"])
        if _sha(content[: stream["offset"]]) != stream["prefix_sha256"]:
            raise ReviewConflict("Observation source changed before dispatch")
        lines, mask = content.split(b"\n"), self._mask()
        for item in batch["observations"]:
            ref = item["source"]
            line = ref.get("line", ref.get("sequence"))
            record = json.loads(lines[line - 1])
            current_ref, public = public_observation(
                stream["source"], line, record, mask
            )
            if current_ref != ref or contracts.digest(public) != item["public_sha256"]:
                raise ReviewConflict(
                    "Observation source or public projection changed before dispatch"
                )

    def advance(self, *, stream_id, request_id, retry_missing=False):
        if type(retry_missing) is not bool:
            raise TypeError("retry_missing must be boolean")
        payload = {
            "operation": "mirror.advance",
            "stream_id": stream_id,
            "retry_missing": retry_missing,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        with self._lease(stream_id):
            with self._read() as db:
                stream = self._stream(db, stream_id)["content"]
                pending = self._pending(db, stream)
            if pending is None:
                return self._write(
                    request_id, payload, lambda db: self._stream(db, stream_id)
                )
            batch = pending["content"]
            if batch["status"] == "reconciliation_failed":
                raise ValueError("Recheck this batch after repairing index visibility")
            if batch["attempts"] == 0 and not batch["scan_complete"]:
                self._reconcile(
                    stream_id,
                    batch["id"],
                    "mirror-preflight-" + contracts.digest(request_id),
                    {
                        "operation": "mirror.preflight",
                        "stream_id": stream_id,
                        "request_id": request_id,
                    },
                )
                with self._read() as db:
                    batch = self._object(db, "observation_batch", batch["id"])[
                        "content"
                    ]
                if batch["status"] == "visible" or not batch["scan_complete"]:
                    return self._write(
                        request_id,
                        payload,
                        lambda db: {
                            "batch_id": batch["id"],
                            "state": "visible"
                            if batch["status"] == "visible"
                            else "preflight_pending",
                            "publication": "not_repeated",
                        },
                    )
            initial = batch["attempts"] == 0 and batch["scan_complete"]
            if batch["status"] != "queued" and not retry_missing and not initial:
                return self._reconcile(stream_id, batch["id"], request_id, payload)
            if not stream["enabled"] or stream["status"] != "active":
                raise ValueError("Observation stream is quiesced")
            self._fresh(stream, batch)
            target = self._target(stream)
            verified = target.project()
            if verified["state"] != "verified":
                raise ValueError(
                    "Observation project binding is unavailable or changed"
                )
            fresh = False

            def admit(db):
                nonlocal fresh
                current = self._stream(db, stream_id)["content"]
                row = self._object(db, "observation_batch", batch["id"])
                state = row["content"]
                if not current["enabled"] or current["status"] != "active":
                    raise ValueError("Observation stream was quiesced")
                if (
                    state["status"] != "queued"
                    and not (state["attempts"] == 0 and state["scan_complete"])
                    and (
                        not retry_missing
                        or not state["scan_complete"]
                        or state["attempts"] >= 3
                    )
                ):
                    raise ValueError(
                        "Retry requires a completed reconciliation scan and fewer than three dispatches"
                    )
                missing = [
                    item["span"]["spanId"]
                    for item in state["observations"]
                    if item["span"]["spanId"] not in state["seen"]
                ]
                state.update(
                    status="sending",
                    attempts=state["attempts"] + 1,
                    scan_complete=False,
                    cursor=None,
                )
                self._save_object(
                    db, "observation_batch", batch["id"], row["version"], state
                )
                fresh = True
                return {"batch_id": batch["id"], "missing": missing}

            admitted = self._write(
                "mirror-admit-" + contracts.digest(request_id), payload, admit
            )
            if not fresh:
                return self._reconcile(
                    stream_id, admitted["batch_id"], request_id, payload
                )
            spans = [
                item["span"]
                for item in batch["observations"]
                if item["span"]["spanId"] in admitted["missing"]
            ]
            target = self._target(stream)
            try:
                result = target.publish(envelope(spans, service_name=SERVICE_NAME))
            except (ValueError, OSError):
                result = {
                    "state": "unknown",
                    "reason": "dispatch_completion_unavailable",
                }

            def checkpoint(db):
                current = self._object(db, "observation_batch", batch["id"])
                state = current["content"]
                state.update(status=result["state"], receipt=result)
                self._save_object(
                    db, "observation_batch", batch["id"], current["version"], state
                )
                return {"batch_id": batch["id"], **result}

            return self._write(request_id, payload, checkpoint)

    def reconcile(self, *, stream_id, request_id):
        with self._lease(stream_id):
            with self._read() as db:
                stream = self._stream(db, stream_id)["content"]
                pending = self._pending(db, stream)
            payload = {"operation": "mirror.reconcile", "stream_id": stream_id}
            if pending is None:
                return self._write(
                    request_id, payload, lambda db: self._stream(db, stream_id)
                )
            return self._reconcile(stream_id, pending["id"], request_id, payload)

    def _reconcile(self, stream_id, batch_id, request_id, payload):
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        with self._read() as db:
            stream = self._stream(db, stream_id)["content"]
            batch = self._object(db, "observation_batch", batch_id)["content"]
        target = self._target(stream)
        if batch["status"] == "reconciliation_failed":
            raise ValueError("Recheck this batch after repairing index visibility")
        if target.project()["state"] != "verified":
            raise ValueError("Observation project binding is unavailable or changed")
        result = self._target(stream).observations(
            trace_id=stream["trace_id"],
            from_time=batch["from_time"],
            to_time=batch["to_time"],
            cursor=batch["cursor"],
            limit=batch.get("page_size", 100),
        )
        if result.get("reason") == "oversized_response":

            def reduce_page(db):
                current = self._object(db, "observation_batch", batch_id)
                body = current["content"]
                size = body.get("page_size", 100)
                body.update(
                    page_size=max(1, size // 2), cursor=None, scan_complete=False
                )
                if size == 1:
                    body["status"] = "reconciliation_failed"
                self._save_object(
                    db, "observation_batch", batch_id, current["version"], body
                )
                return {
                    "batch_id": batch_id,
                    "status": "page_size_reduced"
                    if size > 1
                    else "reconciliation_failed",
                    "page_size": body["page_size"],
                }

            return self._write(request_id, payload, reduce_page)
        if result["state"] != "visible_page":
            return self._write(
                request_id,
                payload,
                lambda db: {
                    "batch_id": batch_id,
                    "status": "reconciliation_unavailable",
                    "receipt": result,
                },
            )
        expected = {item["span"]["spanId"]: item for item in batch["observations"]}
        found = set(batch["seen"])
        for row in result["items"]:
            item = expected.get(row.get("id")) if isinstance(row, dict) else None
            if item is None:
                continue
            if (
                row.get("traceId") != stream["trace_id"]
                or (row.get("metadata") or {}).get("diana_projection_sha256")
                != item["public_sha256"]
                or row.get("input") != item["input"]
                or row.get("output") != item["output"]
            ):
                raise ReviewConflict(
                    "Indexed observation identity/IO conflicts with its admitted source"
                )
            found.add(row["id"])
        cursor = result["cursor"]
        if cursor is not None and (
            not isinstance(cursor, str)
            or not cursor
            or len(cursor) > 4096
            or cursor == batch["cursor"]
        ):
            raise ValueError("Observation cursor did not advance")
        if batch["page_count"] >= 1000:
            raise ValueError("Observation reconciliation exceeds 1000 cursor pages")

        def checkpoint(db):
            current = self._object(db, "observation_batch", batch_id)
            body = current["content"]
            previously_visible = body["status"] == "visible"
            previous_count = len(body["seen"])
            visible = found == set(expected)
            body.update(
                seen=sorted(found),
                cursor=cursor,
                scan_complete=cursor is None,
                page_count=body["page_count"] + 1,
                status="visible" if visible else "awaiting_visibility",
            )
            body["last_verified_at"] = datetime.now(timezone.utc).isoformat()
            self._save_object(
                db, "observation_batch", batch_id, current["version"], body
            )
            if len(found) > previous_count or (visible and not previously_visible):
                state = self._stream(db, stream_id)
                content = state["content"]
                content["visible"] += len(found) - previous_count
                if visible and not previously_visible:
                    content["queued_bytes"] -= body["bytes"]
                self._save_object(
                    db, "observation_stream", stream_id, state["version"], content
                )
            return {
                "batch_id": batch_id,
                "status": body["status"],
                "visible": len(found),
                "total": len(expected),
                "cursor": cursor,
                "scan_complete": body["scan_complete"],
            }

        return self._write(request_id, payload, checkpoint)
