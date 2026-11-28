"""Deterministic Bio inspection, distinct from scientific scoring or model use."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter

from alphadiana.results.bio.materialization import materialization_report
from alphadiana.results.inspection.provider_exchanges import saved_provider_events


def _canonical_json(native):
    if not isinstance(native, str):
        return None
    try:
        return json.dumps(
            json.loads(native),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (ValueError, TypeError):
        return None


def _projection(content, native):
    try:
        page = json.loads(content) if isinstance(content, str) else content
    except ValueError:
        page = None
    if not isinstance(page, dict) or not isinstance(page.get("observation_page"), str):
        return {
            "kind": "verbatim"
            if native is not None and content == native
            else "unverified"
        }
    offset, total, text = (
        page.get("offset"),
        page.get("total_characters"),
        page["observation_page"],
    )
    valid = (
        type(offset) is int
        and offset >= 0
        and type(total) is int
        and total >= 0
        and offset + len(text) <= total
        and isinstance(native, str)
        and total == len(native)
        and native[offset : offset + len(text)] == text
    )
    canonical = _canonical_json(native)
    canonical_match = (
        canonical is not None
        and type(offset) is int
        and offset >= 0
        and type(total) is int
        and total == len(canonical)
        and offset + len(text) <= total
        and canonical[offset : offset + len(text)] == text
    )
    return {
        "kind": "observation_page",
        "offset": offset,
        "characters": len(text),
        "total_characters": total,
        "advertised_complete": page.get("complete")
        if type(page.get("complete")) is bool
        else None,
        "recall": page.get("recall"),
        "matches_native_slice": valid,
        "matches_canonical_json_slice": canonical_match,
    }


def _coverage(supplied, native):
    if native is not None and any(item["equals_native"] for item in supplied):
        return {
            "verified_characters": len(native) if isinstance(native, str) else None,
            "complete": True,
            "basis": "verbatim_saved_request",
        }
    intervals = sorted(
        (p["offset"], p["offset"] + p["characters"])
        for item in supplied
        for p in [item["projection"]]
        if p.get("matches_native_slice")
    )
    representation, basis = native, "union_of_saved_native_slices"
    if not intervals:
        intervals = sorted(
            (p["offset"], p["offset"] + p["characters"])
            for item in supplied
            for p in [item["projection"]]
            if p.get("matches_canonical_json_slice")
        )
        representation, basis = (
            _canonical_json(native),
            "union_of_sorted_compact_json_slices",
        )
    if not intervals:
        return {"verified_characters": None, "complete": None, "basis": "unverified"}
    end, size = 0, 0
    for left, right in intervals:
        size += max(0, right - max(left, end))
        end = max(end, right)
    return {
        "verified_characters": size,
        "complete": size == len(representation),
        "basis": basis,
        **(
            {"representation_characters": len(representation)}
            if basis != "union_of_saved_native_slices"
            else {}
        ),
    }


def inspect_bio_trace(trace: dict, published: dict) -> dict:
    """Summarize produced returns, saved supplied pages and output agreement."""
    saved_provider_events(
        {
            **trace["identity"],
            "metadata": {"execution_id": trace["identity"].get("execution_id")},
        },
        {"saved_provider_trace": trace},
    )
    messages, exchanges = trace["messages"], trace["exchanges"]
    returns = {m["tool_call_id"]: m for m in messages if m.get("role") == "tool"}
    rows, state = [], []
    for mi, message in enumerate(messages):
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls", []):
            cid, function = call["id"], call["function"]
            args = function["arguments"]
            if isinstance(args, str):
                args = json.loads(args)
            native = returns.get(cid)
            value = native.get("content") if native else None
            try:
                parsed = json.loads(value) if isinstance(value, str) else value
            except ValueError:
                parsed = None
            status, error = None, None
            if isinstance(parsed, dict):
                error = parsed.get("error")
                if error or parsed.get("executed") is False:
                    status = "error"
                elif parsed.get("exit_code") is not None:
                    status = "success" if parsed["exit_code"] == 0 else "error"
                    if status == "error":
                        try:
                            err = json.loads(parsed.get("stderr", "{}"))
                            error = err.get("error", {}).get("code")
                        except (ValueError, AttributeError, TypeError):
                            pass
            supplied = []
            for xi, exchange in enumerate(exchanges):
                if exchange["message_index"] <= mi:
                    continue
                for ci, observed in enumerate(exchange["request"]["messages"]):
                    if (
                        observed.get("role") == "tool"
                        and observed.get("tool_call_id") == cid
                    ):
                        content = observed.get("content")
                        supplied.append(
                            {
                                "request_index": xi,
                                "message_index": ci,
                                "characters": len(content)
                                if isinstance(content, str)
                                else None,
                                "equals_native": content == value,
                                "projection": _projection(content, value),
                                "source": exchange.get("request_source"),
                                "pointer": (
                                    (exchange.get("request_source") or {}).get(
                                        "pointer", ""
                                    )
                                    + f"/messages/{ci}/content"
                                ),
                            }
                        )
            row = {
                "call_id": cid,
                "tool": function["name"],
                "status": status,
                "error_code": error,
                "arguments": args,
                "native_characters": len(value) if isinstance(value, str) else None,
                "produced_pointer": trace["source"]["pointer"]
                + f"/{messages.index(native)}/content"
                if native
                else None,
                "supplied": supplied,
                "supplied_coverage": _coverage(supplied, value),
                "internal_use": None,
            }
            rows.append(row)
            if function["name"] == "state_predict" and isinstance(parsed, dict):
                result = parsed.get("stdout_json", {}).get("result")
                if result:
                    state.append(
                        {
                            "call_id": cid,
                            "candidate_ids": args["candidate_ids"],
                            "allocation": result["allocation"],
                            "execution_receipt": result["execution_receipt"],
                            "cumulative": result["cumulative_evidence"],
                        }
                    )
    by_id = {row["call_id"]: row for row in rows}
    for row in rows:
        if row["tool"] != "evidence_recall":
            continue
        try:
            result = json.loads(returns[row["call_id"]]["content"])
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(result, dict) or not isinstance(row["arguments"], dict):
            continue
        cid = row["arguments"].get("call_id")
        original = by_id.get(cid)
        if original is None or cid == row["call_id"]:
            continue
        native = returns.get(cid, {}).get("content")
        offset, text = result.get("offset"), result.get("text")
        representation, matching = None, None
        for name, candidate in (
            ("native", native),
            ("sorted_compact_json.v1", _canonical_json(native)),
        ):
            if (
                isinstance(candidate, str)
                and result.get("total_characters") == len(candidate)
                and result.get("sha256")
                == hashlib.sha256(candidate.encode()).hexdigest()
            ):
                representation, matching = candidate, name
                break
        verified = (
            representation is not None
            and isinstance(text, str)
            and type(offset) is int
            and offset >= 0
            and rows.index(original) < rows.index(row)
            and type(row["arguments"].get("offset")) is int
            and row["arguments"].get("offset") == offset
            and result.get("call_id") == cid
            and result.get("next_offset") == offset + len(text) <= len(representation)
            and representation[offset : offset + len(text)] == text
        )
        full = verified and row["supplied_coverage"]["complete"] is True
        original.setdefault("recalls", []).append(
            {
                "call_id": row["call_id"],
                "offset": offset,
                "produced_characters": len(text) if isinstance(text, str) else None,
                "source_verified": verified,
                "source_representation": matching,
                "whole_recalled_text_supplied": full,
                "supplied_return_coverage": row["supplied_coverage"],
                "source": row["produced_pointer"],
                "partial_recall_to_original_mapping": "unverified"
                if not full
                else "verified",
            }
        )
        if full:
            original.setdefault("verified_recall_intervals", []).append(
                {
                    "equals_native": False,
                    "projection": {
                        "matches_native_slice": matching == "native",
                        "matches_canonical_json_slice": matching
                        == "sorted_compact_json.v1",
                        "offset": offset,
                        "characters": len(text),
                    },
                }
            )
    for row in rows:
        intervals = row.pop("verified_recall_intervals", [])
        if intervals:
            row["supplied_coverage"] = _coverage(
                row["supplied"] + intervals, returns[row["call_id"]]["content"]
            )
    for index, row in enumerate(rows):
        if row["status"] != "error":
            continue
        following = next(
            (item for item in rows[index + 1 :] if item["tool"] == row["tool"]), None
        )
        row["following_comparable_request"] = (
            None
            if following is None
            else {
                "call_id": following["call_id"],
                "basis": "same_tool_name_in_same_episode",
                "arguments_changed": following["arguments"] != row["arguments"],
                "status": following["status"],
                "error_code": following["error_code"],
            }
        )
    summary = {
        "schema_version": 1,
        "source": trace["source"],
        "model_calls": len(exchanges),
        "tool_calls": len(rows),
        "tool_status": dict(Counter(row["status"] or "unknown" for row in rows)),
        "errors": dict(
            Counter(str(row["error_code"]) for row in rows if row["error_code"])
        ),
        "published_effects": len(published),
        "negative_effects": sum(v < 0 for v in published.values()),
        "zero_effects": sum(v == 0 for v in published.values()),
        "tools": rows,
        "state_calls": state,
        "materialization": materialization_report(trace.get("controller"), published),
    }
    usage = [exchange.get("usage") for exchange in exchanges]
    summary["usage"] = {
        key: sum(value[key] for value in usage)
        if usage
        and all(
            isinstance(value, dict) and type(value.get(key)) is int and value[key] >= 0
            for value in usage
        )
        else None
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }
    summary["usage"]["source"] = "saved provider responses; not billed currency"
    durations = [
        (exchange.get("outcome") or {}).get("elapsed_seconds") for exchange in exchanges
    ]
    summary["timing"] = {
        "request_elapsed_sum_seconds": sum(durations)
        if durations
        and all(
            type(value) in {int, float} and math.isfinite(value) and value >= 0
            for value in durations
        )
        else None,
        "request_duration_scope": "saved request-outcome elapsed_seconds; not absolute intervals",
        "episode": trace.get("episode_timing"),
        "source": trace.get("timing_source"),
    }
    summary["model_patches"] = []
    for index, exchange in enumerate(exchanges):
        message = messages[exchange["message_index"]]
        try:
            content = json.loads(message.get("content") or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(content, dict) and isinstance(content.get("scores_patch"), dict):
            summary["model_patches"].append(
                {
                    "request_index": index,
                    "values": content["scores_patch"],
                    "retain_state_count": sum(
                        v == "retain_state" for v in content["scores_patch"].values()
                    ),
                    "source": exchange.get("response_source") or trace["source"],
                }
            )
    if state:
        final = state[-1]["cumulative"]
        means = dict(zip(final["keys"], final["columns"]["effect_mean"]["values"]))
        candidates = {g for call in state for g in call["candidate_ids"]}
        summary["state_summary"] = {
            "additional_calls": len(state),
            "resampled_candidates": len(candidates),
            "additional_candidate_cells": sum(
                c["allocation"]["candidate_cells"] for c in state
            ),
            "receipt_duration_ms": sum(
                c["execution_receipt"]["duration_ms"] for c in state
            ),
            "sampled_cell_counts": {
                str(cells): count
                for cells, count in Counter(
                    final["columns"]["sampled_cells"]["values"]
                ).items()
            },
            "published_latest_mean_agreements": sum(
                g in published and abs(published[g] - v) <= 1e-12
                for g, v in means.items()
            ),
            "agreement_is_lineage": False,
        }
        scout = trace.get("scout")
        if scout:
            summary["state_summary"].update(
                scout_candidates=scout["candidate_count"],
                new_candidate_coverage=len(candidates - set(scout["candidate_ids"])),
                scout_receipt_duration_ms=scout["execution_receipt"]["duration_ms"],
                scout_source=trace.get("scout_source"),
                resampled_updated_mean_agreements=sum(
                    candidate in published
                    and abs(published[candidate] - means[candidate]) <= 1e-12
                    for candidate in candidates
                    if candidate in means
                ),
                resampled_initial_scout_agreements=sum(
                    candidate in published
                    and abs(published[candidate] - scout["effects"][candidate]) <= 1e-12
                    for candidate in candidates
                    if candidate in scout.get("effects", {})
                ),
            )
    return summary
