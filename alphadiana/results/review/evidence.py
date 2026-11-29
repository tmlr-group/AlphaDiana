"""Bound source selections to retained result rows without changing their bytes."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from alphacore.storage import read_bytes

from alphadiana.results.paths import relative_result_path, require_active_run
from alphadiana.results.review.contracts import canonical, digest

SOURCE_LIMIT = 64 * 1024 * 1024


class ReviewConflict(ValueError):
    """The selected source, revision or idempotency key no longer matches."""


def rows(root: Path, run_id: str):
    relative_result_path(run_id, label="run_id")
    require_active_run(root, run_id)
    content = read_bytes(root, run_id + ".jsonl", limit=SOURCE_LIMIT)
    records = []
    for number, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict) or not isinstance(record.get("task_id"), str):
            raise TypeError(f"Invalid result at line {number}")
        ref = {"run_id": run_id, "line": number, "sha256": digest(record)}
        records.append((ref, record))
    return content, records


def resolve_sources(root: Path, refs: list[dict], *, max_bytes: int):
    grouped = {}
    for index, ref in enumerate(refs):
        if (
            not isinstance(ref, dict)
            or set(ref) != {"run_id", "line", "sha256"}
            or type(ref["line"]) is not int
        ):
            raise ValueError("source requires run_id, line and sha256")
        if not isinstance(ref["run_id"], str) or not isinstance(ref["sha256"], str):
            raise TypeError("source run_id and sha256 must be text")
        grouped.setdefault(ref["run_id"], []).append((index, ref))
    selected = [None] * len(refs)
    size = 0
    for run_id, group in grouped.items():
        _, records = rows(root, run_id)
        available = {(ref["line"], ref["sha256"]): record for ref, record in records}
        for index, ref in group:
            record = available.get((ref["line"], ref["sha256"]))
            if record is None:
                raise ReviewConflict(
                    "Selected source changed or is unavailable; select the current evidence"
                )
            size += len(canonical(record).encode())
            if size > max_bytes:
                raise ValueError(
                    "Selected evidence exceeds the queue snapshot size limit"
                )
            selected[index] = record
    return selected


def resolve(root: Path, ref: dict):
    return resolve_sources(root, [ref], max_bytes=SOURCE_LIMIT)[0]


def public_record(ref, record, *, detail=False, mask=None):
    result = {
        "source": ref,
        "task_id": record["task_id"],
        "sample_index": record.get("sample_index", 0),
        "attempt_id": record.get("attempt_id"),
        "agent": record.get("agent_name"),
        "timestamp": record.get("timestamp"),
        "official_score": {
            k: record.get(k) for k in ("score", "correct", "score_status")
        },
    }
    if detail:
        result.update(
            {
                k: record.get(k)
                for k in (
                    "problem",
                    "predicted",
                    "raw_output",
                    "trajectory",
                    "request_messages",
                    "token_usage",
                    "wall_time_sec",
                    "finish_reason",
                )
            }
        )
        result["coverage"] = {"timing": "task_duration_only", "call_timing": "unknown"}
        assets = (record.get("metadata") or {}).get("resolved_assets")
        if (
            isinstance(assets, dict)
            and isinstance(assets.get("content"), dict)
            and assets["content"].get("schema") == "diana.resolved-assets.v1"
        ):
            result["asset_provenance"] = assets
    from alphadiana.measurement.contracts import public_solver_content
    from alphadiana.results.store import _redact_for_persistence

    original = canonical(result)
    for name in ("predicted", "trajectory", "request_messages", "asset_provenance"):
        if name in result:
            result[name] = public_solver_content(result[name])
    projected = _redact_for_persistence(result)
    if mask is not None:
        projected = mask(projected)
    projected["projection"] = {
        "policy": "diana.persistence-mask.v1",
        "masked": canonical(projected) != original,
    }
    return projected


def observations(root, *, run_id, cursor=None, limit=50, search="", mask=None):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if not isinstance(search, str) or len(search) > 1000:
        raise ValueError("search must be text up to 1000 characters")
    content, records = rows(root, run_id)
    identity = digest({"source": hashlib.sha256(content).hexdigest(), "search": search})
    offset = 0
    if cursor:
        try:
            saved = json.loads(base64.urlsafe_b64decode(cursor))
            if saved["identity"] != identity:
                raise ReviewConflict("Source or query changed; restart pagination")
            offset = saved["offset"]
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, ReviewConflict):
                raise
            raise ValueError("invalid observation cursor") from exc

    def matches(ref, record):
        if not search:
            return True
        public = public_record(ref, record, detail=True, mask=mask)
        return (
            search.casefold()
            in canonical(
                {
                    key: public.get(key)
                    for key in (
                        "task_id",
                        "problem",
                        "predicted",
                        "raw_output",
                        "trajectory",
                    )
                }
            ).casefold()
        )

    selected = [(ref, record) for ref, record in records if matches(ref, record)]
    page = selected[offset : offset + limit]
    next_offset = offset + len(page)
    next_cursor = None
    if next_offset < len(selected):
        next_cursor = base64.urlsafe_b64encode(
            canonical({"identity": identity, "offset": next_offset}).encode()
        ).decode()
    return {
        "items": [public_record(ref, r, mask=mask) for ref, r in page],
        "cursor": next_cursor,
        "total": len(selected),
    }
