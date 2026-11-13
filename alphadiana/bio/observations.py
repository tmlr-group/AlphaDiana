"""Deterministic Bio inspection, distinct from scientific scoring or model use."""

from __future__ import annotations

import json
from collections import Counter

from alphadiana.bio.materialization import materialization_report
from alphadiana.results.saved_provider import saved_provider_events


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
                + f"/native_messages/{messages.index(native)}/content"
                if native
                else None,
                "supplied": supplied,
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
            "sampled_cell_counts": dict(
                Counter(final["columns"]["sampled_cells"]["values"])
            ),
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
            )
    return summary
