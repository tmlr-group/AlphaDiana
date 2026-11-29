"""Public index observations from canonical run records and execution events."""

from __future__ import annotations

import hashlib
import json
import math

from alphacore.trace_encoding import observation
from alphacore.storage import read_bytes

from alphadiana.measurement.contracts import public_solver_content
from alphadiana.results.paths import relative_result_path, require_active_run
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import SOURCE_LIMIT, public_record
from alphadiana.results.store import _redact_for_persistence
from alphadiana.services.observations.store import ATTRIBUTE_PREFIX

INLINE_BYTES = 32 * 1024


def source_contract(source):
    if (
        not isinstance(source, dict)
        or set(source) != {"kind", "id"}
        or source["kind"] not in {"run", "execution"}
        or not isinstance(source["id"], str)
        or not 1 <= len(source["id"]) <= 200
    ):
        raise ValueError(
            "Observation source requires a run or native execution identity"
        )
    if source["kind"] == "run":
        relative_result_path(source["id"], label="run_id")
    return dict(source)


def source_bytes(store, source):
    if source["kind"] == "run":
        require_active_run(store.root, source["id"])
        return read_bytes(store.root, source["id"] + ".jsonl", limit=SOURCE_LIMIT)
    with store._read() as db:
        execution = db.execute(
            "SELECT kind FROM executions WHERE id=?", (source["id"],)
        ).fetchone()
        if execution is None:
            raise FileNotFoundError("Native observation execution is unavailable")
        parts, size = [], 0
        for sequence, row in enumerate(
            db.execute(
                "SELECT sequence,body FROM execution_events WHERE execution_id=? ORDER BY sequence",
                (source["id"],),
            ),
            1,
        ):
            if row["sequence"] != sequence or sequence > 100000:
                raise ValueError(
                    "Native observation sequence is incomplete or exceeds admission"
                )
            raw = (
                contracts.canonical(
                    {
                        "sequence": sequence,
                        "event": json.loads(row["body"]),
                        "producer": execution["kind"],
                    }
                )
                + "\n"
            ).encode()
            size += len(raw)
            if size > SOURCE_LIMIT:
                raise ValueError("Native observation source exceeds 64 MiB")
            parts.append(raw)
    return b"".join(parts)


def public_observation(source, line, record, mask):
    sha = contracts.digest(record)
    if source["kind"] == "run":
        ref = {"run_id": source["id"], "line": line, "sha256": sha}
        public = public_record(ref, record, detail=True)
    else:
        ref = {"execution_id": source["id"], "sequence": line, "sha256": sha}
        public = {"source": ref, **record}
    projected = public_solver_content(public)
    if source["kind"] == "run":
        # Canonical public score metadata is allowed; protected references and
        # nested payload scores remain subject to the solving projection.
        score = public["official_score"].get("score")
        projected["official_score"] = {
            "score": score
            if type(score) in {int, float} and math.isfinite(score)
            else None,
            "correct": public["official_score"].get("correct")
            if type(public["official_score"].get("correct")) is bool
            else None,
            "score_status": public["official_score"].get("score_status")
            if isinstance(public["official_score"].get("score_status"), str)
            else None,
        }
    projected = mask(_redact_for_persistence(projected))
    projected["projection"] = {
        "policy": "diana.observation-public.v1",
        "masked": bool(public.get("projection", {}).get("masked"))
        or contracts.canonical(projected) != contracts.canonical(public),
    }
    return ref, projected


def _inline(value):
    raw = contracts.canonical(value).encode()
    return raw[:INLINE_BYTES].decode("utf-8", errors="ignore"), {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "truncated": len(raw) > INLINE_BYTES,
    }


def project(source, line, record, *, mask, trace_id, stamp_ns):
    ref, public = public_observation(source, line, record, mask)
    public_sha = contracts.digest(public)
    span_id = contracts.digest([trace_id, ref])[:16]
    content, coverage = _inline(public)
    # This is an index event. Never substitute index admission time for a model
    # execution interval, or duplicate canonical Analyzer usage on parent spans.
    attributes = {
        ATTRIBUTE_PREFIX + "type": "event",
        ATTRIBUTE_PREFIX + "input": contracts.canonical(ref),
        ATTRIBUTE_PREFIX + "output": content,
        ATTRIBUTE_PREFIX + "metadata.diana_source": ref,
        ATTRIBUTE_PREFIX + "metadata.diana_projection_sha256": public_sha,
        ATTRIBUTE_PREFIX + "metadata.diana_inline_coverage": coverage,
        ATTRIBUTE_PREFIX
        + "metadata.diana_clock_basis": "index_admission_not_execution",
        ATTRIBUTE_PREFIX + "metadata.diana_capture_kind": source["kind"],
    }
    identity = (
        {
            key: public.get(key)
            for key in ("task_id", "sample_index", "attempt_id", "agent")
        }
        if source["kind"] == "run"
        else {
            "request_id": public.get("event", {}).get("request_id"),
            "event_kind": public.get("event", {}).get("kind"),
            "producer": public.get("producer"),
        }
    )
    attributes.update(
        {
            ATTRIBUTE_PREFIX + "metadata.diana_" + key: value
            for key, value in identity.items()
            if value is not None
        }
    )
    return {
        "source": ref,
        "public_sha256": public_sha,
        "input": contracts.canonical(ref),
        "output": content,
        "span": observation(
            trace_id=trace_id,
            span_id=span_id,
            name="Diana native " + source["kind"],
            start_ns=stamp_ns,
            end_ns=stamp_ns,
            attributes=attributes,
        ),
    }
