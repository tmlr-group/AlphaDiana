"""Project retained provider exchanges; produced and supplied data stay separate."""
from __future__ import annotations
import json


def saved_provider_events(record: dict, evidence: dict) -> list[dict]:
    """Read an explicit offline exchange contract, without sequence-only joins."""
    trace = evidence["saved_provider_trace"]
    if trace.get("schema_version") != 1:
        raise ValueError("Unsupported saved provider trace")
    identity = trace["identity"]
    for key in ("task_id", "sample_index", "attempt_id"):
        if identity.get(key) != record.get(key):
            raise ValueError(f"Saved provider identity mismatch: {key}")
    if identity.get("execution_id") != record.get("metadata", {}).get("execution_id"):
        raise ValueError("Saved provider execution mismatch")
    source = trace["source"]
    digest = source.get("sha256")
    if (not isinstance(digest, str) or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
            or not isinstance(source.get("pointer"), str) or not source["pointer"]):
        raise ValueError("Saved provider trace requires a snapshot digest and pointer")
    messages, exchanges = trace["messages"], trace["exchanges"]
    events, calls, returns = [], {}, {}
    for mi, message in enumerate(messages):
        if message.get("role") == "tool":
            cid = message.get("tool_call_id")
            if not cid or cid in returns:
                raise ValueError("Ambiguous saved tool return identity")
            returns[cid] = (mi, message)
    models = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
    if [x["message_index"] for x in exchanges] != models:
        raise ValueError("Exchanges must cover retained responses exactly")
    for xi, exchange in enumerate(exchanges):
        mi = exchange["message_index"]
        message = messages[mi]
        origin = {**source, "field": f"exchanges[{xi}]",
                  "request_source": exchange.get("request_source"),
                  "response_source": exchange.get("response_source")}
        request_origin = exchange.get("request_source")
        if not isinstance(request_origin, dict):
            request_origin = origin
        response_origin = exchange.get("response_source")
        if not isinstance(response_origin, dict):
            response_origin = origin
        reqid, mid = f"provider-request:{xi}", f"provider-response:{xi}"
        request = {"id": reqid, "kind": "model_request",
                   "label": f"Saved request {xi + 1}", "source": request_origin,
                   "inputs": [], "outputs": [{"id": reqid + ":context",
                       "kind": "request_context", "content": exchange["request"],
                       "source": request_origin}]}
        model = {"id": mid, "kind": "model_response", "label": f"Model reply {xi + 1}",
                 "source": response_origin, "inputs": [reqid + ":context"],
                 "usage": exchange.get("usage"),
                 "outputs": [{"id": mid + ":content", "content": message.get("content"),
                              "source": response_origin}]}
        reasoning = message.get("reasoning") or message.get("reasoning_content")
        if reasoning:
            model["outputs"].append({"id": mid + ":reasoning", "kind": "reasoning",
                                     "content": reasoning, "source": response_origin})
        events.extend([request, model])
        for call in message.get("tool_calls", []):
            cid = call["id"]
            if cid in calls:
                raise ValueError("Duplicate saved tool call identity")
            function = call["function"]
            args = function["arguments"]
            if isinstance(args, str):
                args = json.loads(args)
            tid, aid = "provider-tool:" + cid, "provider-tool:" + cid + ":arguments"
            model["outputs"].append({"id": aid, "kind": "tool_arguments",
                                     "content": args, "source": origin})
            tool = {"id": tid, "kind": "tool_call", "label": function["name"],
                    "source": {**origin, "native_call_id": cid},
                    "inputs": [aid], "outputs": [], "status": None}
            if cid in returns:
                ri, result = returns[cid]
                value = result.get("content")
                parsed = value
                if isinstance(value, str):
                    try:
                        parsed = json.loads(value)
                    except ValueError:
                        pass
                if isinstance(parsed, dict):
                    if parsed.get("error") or parsed.get("executed") is False:
                        tool["status"] = "error"
                    elif parsed.get("exit_code") is not None:
                        tool["status"] = "success" if parsed["exit_code"] == 0 else "error"
                tool["outputs"].append({"id": tid + ":return", "kind": "tool_result",
                    "content": value, "source": {**source, "field": f"messages[{ri}]",
                        "pointer": source["pointer"] + f"/native_messages/{ri}/content"}})
            else:
                tool["gaps"] = ["saved_tool_return_missing"]
            calls[cid] = (mi, tool)
            events.append(tool)
    for xi, exchange in enumerate(exchanges):
        request = next(e for e in events if e["id"] == f"provider-request:{xi}")
        for ci, supplied in enumerate(exchange["request"]["messages"]):
            if supplied.get("role") != "tool":
                continue
            cid = supplied.get("tool_call_id")
            if cid not in calls:
                request.setdefault("gaps", []).append("supplied_tool_call_unmatched")
                continue
            mi, tool = calls[cid]
            if mi >= exchange["message_index"] or cid not in returns:
                request.setdefault("gaps", []).append("supplied_tool_call_temporal_conflict")
                continue
            pid = f"provider-projection:{xi}:{ci}"
            original = returns[cid][1].get("content")
            content = supplied.get("content")
            projection = {"id": pid, "kind": "observation_projection",
                "label": "Supplied tool observation",
                "inputs": [tool["id"] + ":return"],
                "outputs": [{"id": pid + ":content", "kind": "supplied_observation",
                    "content": content,
                    "source": {**exchange.get("request_source", source),
                        "field": f"exchanges[{xi}].request.messages[{ci}]",
                        "pointer": exchange.get("request_source", source).get("pointer", "") + f"/messages/{ci}/content"}}],
                "source": {**source, "native_call_id": cid,
                    "relationship": "explicit_tool_call_id_in_saved_request",
                    "content_equal": original == content,
                    "projection_rule": "identity" if original == content else "unknown"}}
            events.append(projection)
            request["inputs"].append(pid + ":content")
    if events:
        events[0]["gaps"] = list(trace.get("gaps", []))
    return events
