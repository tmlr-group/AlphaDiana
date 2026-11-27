"""Queryable observation projections stored inside the native workspace snapshot."""

from __future__ import annotations

import json
import re
from datetime import datetime

from alphacore.trace_encoding import MAX_BYTES

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict

DESTINATION = "workspace"
SERVICE_NAME = "diana.native"
PROFILE = "diana.observation-index.v1"
FINGERPRINT = contracts.digest(PROFILE)
ATTRIBUTE_PREFIX = "alpha.observation."


class WorkspaceObservationIndex:
    def __init__(self, store):
        self.store = store

    def available(self):
        return [{"id": DESTINATION, "profile": PROFILE}]

    def fingerprint(self, name):
        if name != DESTINATION:
            raise ValueError("The native observation destination is 'workspace'")
        return FINGERPRINT

    def target(self, name, *, timeout=5):
        self.fingerprint(name)
        return self

    def projection_policy(self):
        return self.store.mask

    def project(self):
        return {"state": "verified"}

    def publish(self, body):
        spans = body["resourceSpans"][0]["scopeSpans"][0]["spans"]
        with self.store._read() as db, db:
            for span in spans:
                attrs = {item["key"]: item["value"] for item in span["attributes"]}
                source = attrs[ATTRIBUTE_PREFIX + "input"]["stringValue"]
                row = {
                    "id": span["spanId"],
                    "traceId": span["traceId"],
                    "input": source,
                    "output": attrs[ATTRIBUTE_PREFIX + "output"]["stringValue"],
                    "metadata": {
                        "diana_source": json.loads(source),
                        **{
                            key.removeprefix(ATTRIBUTE_PREFIX + "metadata."): value[
                                "stringValue"
                            ]
                            for key, value in attrs.items()
                            if key.startswith(ATTRIBUTE_PREFIX + "metadata.")
                            and "stringValue" in value
                        },
                    },
                }
                encoded = contracts.canonical(row)
                lookup = (row["traceId"], row["id"])
                added = db.execute(
                    "INSERT INTO observation_index_entries VALUES (?,?,?,?) "
                    "ON CONFLICT(trace_id,span_id) DO NOTHING",
                    (*lookup, int(span["startTimeUnixNano"]), encoded),
                )
                if not added.rowcount:
                    current = db.execute(
                        "SELECT body FROM observation_index_entries WHERE trace_id=? AND span_id=?",
                        lookup,
                    ).fetchone()
                    if current["body"] != encoded:
                        raise ReviewConflict(
                            "Observation identity already binds a different projection"
                        )
        return {"state": "accepted", "visibility": "reconciliation_required"}

    def observations(
        self, *, trace_id, cursor=None, limit=100, from_time=None, to_time=None
    ):
        if cursor is not None and (
            not isinstance(cursor, str) or not re.fullmatch(r"[0-9a-f]{16}", cursor)
        ):
            raise ValueError("Observation cursor must be a span identity")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Observation queries admit between 1 and 100 rows")
        start = (
            int(datetime.fromisoformat(from_time).timestamp() * 1e9) if from_time else 0
        )
        end = (
            int(datetime.fromisoformat(to_time).timestamp() * 1e9)
            if to_time
            else 2**63 - 1
        )
        with self.store._read() as db:
            rows = db.execute(
                "SELECT span_id,body FROM observation_index_entries "
                "WHERE trace_id=? AND span_id>? AND observed_ns BETWEEN ? AND ? "
                "ORDER BY span_id LIMIT ?",
                (trace_id, cursor or "", start, end, limit + 1),
            ).fetchall()
        rows_size = sum(len(row["body"].encode()) for row in rows[:limit])
        if rows_size > MAX_BYTES:
            return {"state": "unknown", "reason": "oversized_response"}
        return {
            "state": "visible_page",
            "items": [json.loads(row["body"]) for row in rows[:limit]],
            "cursor": rows[limit - 1]["span_id"] if len(rows) > limit else None,
        }

    def delete_trace(self, trace_id):
        with self.store._read() as db, db:
            db.execute(
                "DELETE FROM observation_index_entries WHERE trace_id=?", (trace_id,)
            )
        return {"state": "accepted", "visibility": "reconciliation_required"}
