"""Queue lifecycle operations under ObservationQueue's existing ownership."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timedelta, timezone

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.observation_sources import source_bytes


def resume(queue, *, stream_id, request_id):
    with queue._lease(stream_id):

        def action(db):
            current = queue._stream(db, stream_id)
            body = current["content"]
            if body["status"] != "active":
                raise ValueError("Purging or purged observations require a new stream")
            queue._target(body)
            raw = source_bytes(queue, body["source"])
            if (
                hashlib.sha256(raw[: body["offset"]]).hexdigest()
                != body["prefix_sha256"]
            ):
                raise ReviewConflict(
                    "Observation source changed; reconcile its previous mirror first"
                )
            body["enabled"] = True
            return queue._save_object(
                db, "observation_stream", stream_id, current["version"], body
            )

        return queue._write(
            request_id, {"operation": "mirror.resume", "stream_id": stream_id}, action
        )


def flush(queue, *, stream_id, request_id, max_steps=6, seconds=10):
    if (
        type(max_steps) is not int
        or not 1 <= max_steps <= 12
        or type(seconds) is not int
        or not 1 <= seconds <= 30
    ):
        raise ValueError("Flush requires 1–12 steps and a 1–30 second deadline")
    payload = {
        "operation": "mirror.flush",
        "stream_id": stream_id,
        "max_steps": max_steps,
        "seconds": seconds,
    }
    retained = queue.retained_receipt(request_id, payload)
    if retained is not None:
        return retained
    admission = queue._write(
        "mirror-flush-admit-" + contracts.digest(request_id),
        payload,
        lambda db: {
            "batches": list(queue._stream(db, stream_id)["content"]["batches"])
        },
    )
    bounded = type(queue)(
        queue.root,
        targets=queue.targets,
        actor=queue.actor,
        mask_factory=queue.mask_factory,
        validate_actor=queue.validate_actor,
        deadline=time.monotonic() + seconds,
    )
    steps = 0
    for index in range(max_steps):
        with queue._read() as db:
            stream = queue._stream(db, stream_id)["content"]
            batches = [
                queue._object(db, "observation_batch", identity)["content"]
                for identity in admission["batches"]
            ]
            remaining = [body for body in batches if body["status"] != "visible"]
        if not remaining or (
            not stream["enabled"] and remaining[0]["status"] == "queued"
        ):
            break
        try:
            bounded.advance(
                stream_id=stream_id,
                request_id="mirror-flush-step-" + contracts.digest([request_id, index]),
            )
        except TimeoutError:
            break
        steps += 1
    with queue._read() as db:
        remaining = sum(
            queue._object(db, "observation_batch", identity)["content"]["status"]
            != "visible"
            for identity in admission["batches"]
        )
    return queue._write(
        request_id,
        payload,
        lambda db: {
            "steps": steps,
            "remaining_batches": remaining,
            "state": "flushed" if not remaining else "remaining_durable",
            "job_completion": "independent",
        },
    )


def _purge_windows(state, batches):
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    starts = [datetime.fromisoformat(body["from_time"]) for body in batches]
    if state.get("created_at"):
        starts.append(
            datetime.fromisoformat(state["created_at"]) - timedelta(seconds=1)
        )
    low = min(starts) if starts else now - timedelta(seconds=2)
    high = max([now, *[datetime.fromisoformat(body["to_time"]) for body in batches]])
    windows = []
    while low < high:
        end = min(high, low + timedelta(days=2))
        windows.append({"from_time": low.isoformat(), "to_time": end.isoformat()})
        if len(windows) > 1000:
            raise ValueError("Observation deletion exceeds 1000 fixed windows")
        low = end
    return windows


def purge(queue, *, stream_id, request_id, retry_delete=False):
    """Acknowledge deletion separately from its bounded visibility scans."""
    if type(retry_delete) is not bool:
        raise TypeError("retry_delete must be boolean")
    payload = {
        "operation": "mirror.purge",
        "stream_id": stream_id,
        "retry_delete": retry_delete,
    }
    retained = queue.retained_receipt(request_id, payload)
    if retained is not None:
        return retained
    with queue._lease(stream_id):
        with queue._read() as db:
            state = queue._stream(db, stream_id)["content"]
            batches = [
                queue._object(db, "observation_batch", identity)["content"]
                for identity in state["batches"]
            ]
        if state["enabled"]:
            raise ValueError(
                "Quiesce observation publishers before deleting their mirror"
            )
        if (
            any(body["attempts"] and body["status"] != "visible" for body in batches)
            and state["status"] != "purging"
        ):
            raise ValueError(
                "Reconcile every uncertain publication before deleting the mirror"
            )
        if state["status"] == "purged":
            return queue._write(
                request_id, payload, lambda db: queue._stream(db, stream_id)
            )
        if queue._target(state).project()["state"] != "verified":
            raise ValueError("Observation project binding is unavailable or changed")
        if state["status"] != "purging" or retry_delete:
            fresh = False

            def admit(db):
                nonlocal fresh
                row = queue._stream(db, stream_id)
                body = row["content"]
                if body.get("delete_attempts", 0) >= 3:
                    raise ValueError(
                        "Observation deletion requires operator recovery after three attempts"
                    )
                body.update(
                    status="purging",
                    delete_window=0,
                    delete_cursor=None,
                    delete_attempts=body.get("delete_attempts", 0) + 1,
                    purge_windows=_purge_windows(body, batches),
                )
                queue._save_object(
                    db, "observation_stream", stream_id, row["version"], body
                )
                fresh = True
                return {"trace_id": body["trace_id"]}

            admitted = queue._write(
                "mirror-delete-admit-" + contracts.digest(request_id), payload, admit
            )
            if fresh:
                result = queue._target(state).delete_trace(admitted["trace_id"])

                def receipt(db):
                    row = queue._stream(db, stream_id)
                    body = row["content"]
                    body["delete_receipt"] = result
                    return queue._save_object(
                        db, "observation_stream", stream_id, row["version"], body
                    )

                return queue._write(request_id, payload, receipt)
        with queue._read() as db:
            state = queue._stream(db, stream_id)["content"]
        windows = state["purge_windows"]
        window = windows[state["delete_window"]]
        result = queue._target(state).observations(
            trace_id=state["trace_id"], **window, cursor=state["delete_cursor"], limit=1
        )
        if result["state"] != "visible_page":
            return queue._write(
                request_id,
                payload,
                lambda db: {"status": "deletion_unverified", "receipt": result},
            )
        cursor = result["cursor"]
        if cursor is not None and (
            not isinstance(cursor, str)
            or not cursor
            or len(cursor) > 4096
            or cursor == state["delete_cursor"]
        ):
            raise ValueError("Remote deletion cursor did not advance")

        def checkpoint(db):
            row = queue._stream(db, stream_id)
            body = row["content"]
            if not result["items"]:
                body["delete_cursor"] = cursor
                if cursor is None:
                    body["delete_window"] += 1
                if body["delete_window"] == len(windows):
                    body["status"] = "purged"
            else:
                body["delete_cursor"] = None
            return queue._save_object(
                db, "observation_stream", stream_id, row["version"], body
            )

        return queue._write(request_id, payload, checkpoint)


def retention_state(db, run_ids):
    derived, blockers, identities = [], [], []
    for row in db.execute(
        "SELECT DISTINCT id FROM objects WHERE kind='observation_stream' ORDER BY id"
    ):
        latest = WorkspaceStore._object(db, "observation_stream", row["id"])["content"]
        if latest["source"]["kind"] != "run" or latest["source"]["id"] not in run_ids:
            continue
        identities.append(row["id"])
        if latest["enabled"] or latest["status"] != "purged":
            blockers.append(
                {
                    "kind": "observation_stream",
                    "id": row["id"],
                    "reason": "quiesce, reconcile and purge this remote mirror before deletion",
                }
            )
        selected = [
            ("observation_stream", row["id"]),
            *(("observation_batch", identity) for identity in latest["batches"]),
        ]
        for kind, identity in selected:
            derived.extend(
                {
                    "kind": kind,
                    "id": identity,
                    "version": item["version"],
                    "sha256": hashlib.sha256(item["body"].encode()).hexdigest(),
                }
                for item in db.execute(
                    "SELECT version,body FROM objects WHERE kind=? AND id=? ORDER BY version",
                    (kind, identity),
                )
            )
    return {"objects": derived, "blockers": blockers, "streams": identities}
