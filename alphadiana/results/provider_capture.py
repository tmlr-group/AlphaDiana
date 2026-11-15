"""Task-bound request evidence and conservative native-context attribution."""

import hashlib
import json
import math


def cache_usage(usage):
    """Preserve declared cache counts; an absent breakdown stays unknown."""
    usage = usage or {}
    details = usage.get("prompt_tokens_details") or {}
    if not isinstance(details, dict):
        details = {}
    read = usage.get("cache_read_tokens", details.get("cached_tokens"))
    write = usage.get("cache_write_tokens", usage.get("cache_creation_input_tokens"))
    return {"cache_read_tokens": read if type(read) is int and read >= 0 else None,
            "cache_write_tokens": write if type(write) is int and write >= 0 else None}


def read_requests(source, record):
    capture = read_capture(source, record)
    if capture is not None:
        graph = source.information_flow(record)
        native = {}
        for node in graph["nodes"]:
            call = (node.get("source") or {}).get("provider_call_id")
            if node.get("kind") == "model_response" and call:
                native.setdefault(call, []).append(node)
        joins = {call: nodes[0] for call, nodes in native.items() if len(nodes) == 1}
        return [{
            "call_id": row["call_id"], "call_index": index,
            "model": row["request"].get("model"), "status_code": row.get("status_code"),
            "message_count": len(row["request"].get("messages", [])),
            "follows_tool_result": any(m.get("role") == "tool" for m in row["request"].get("messages", [])),
            "input_tokens": row["usage"]["prompt_tokens"] if valid_request_usage(row) else None,
            "output_tokens": row["usage"]["completion_tokens"] if valid_request_usage(row) else None,
            **cache_usage(row.get("usage") if valid_request_usage(row) else {}),
            "finish_reasons": row.get("finish_reasons"),
            "started_at": row.get("started_at"), "ended_at": row.get("ended_at"),
            "duration_sec": row.get("duration_sec"),
            "clock_domain": row.get("clock_domain"),
            "usage_status": "measured" if valid_request_usage(row) else "unavailable",
            "agent_id": joins.get(row["call_id"], {}).get("agent_id"),
            "agent_label": joins.get(row["call_id"], {}).get("agent_label"),
            "native_message_id": (joins.get(row["call_id"], {}).get("source") or {}).get("message_id"),
            "native_history_join": (joins.get(row["call_id"], {}).get("source") or {}).get("provider_join_kind", "unavailable; no message-order inference"),
            "source": capture["provenance"],
        } for index, row in enumerate(capture["requests"])]
    request_path = source.workspace_file(record, "provider_requests.jsonl")
    response_path = source.workspace_file(record, "provider_responses.jsonl")
    if request_path is None and response_path is None:
        return []
    if request_path is None:
        raise ValueError("Provider responses have no request identity source")
    def load(path):
        if path is None:
            return [], None
        raw = path.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if any(not isinstance(row, dict) for row in rows):
            raise ValueError("Provider capture rows must be objects")
        ids = [row.get("call_id") for row in rows]
        if any(not isinstance(key, str) or not key for key in ids) or len(ids) != len(set(ids)):
            raise ValueError("Missing or duplicate provider call identity")
        return rows, {"path": str(source.provenance_path(path)), "sha256": hashlib.sha256(raw).hexdigest()}
    requests, request_source = load(request_path)
    responses, response_source = load(response_path)
    response_by_id = {row["call_id"]: row for row in responses}
    if set(response_by_id) - {row["call_id"] for row in requests}:
        raise ValueError("Provider response has no matching request")
    provenance = (record.get("metadata") or {}).get("token_usage_provenance") or {}
    if provenance.get("source") == "provider_response_usage" and provenance.get("complete") is True:
        if len(requests) != provenance.get("requests") or len(responses) != provenance.get("responses"):
            raise ValueError("Provider capture counts disagree with complete usage provenance")
    result = []
    for request in requests:
        response = response_by_id.get(request["call_id"], {})
        if response and request.get("call_index") != response.get("call_index"):
            raise ValueError("Provider call index disagrees for the same call ID")
        usage = {key: response.get(key) for key in ("prompt_tokens", "completion_tokens")}
        usage = {key: value if type(value) is int and value >= 0 else None for key, value in usage.items()}
        generated = any(type(value) is int and value > 0 for key in ("content_lengths", "reasoning_lengths", "tool_call_counts") for value in (response.get(key) or []))
        conflict = usage["completion_tokens"] == 0 and generated
        if conflict:
            usage = dict.fromkeys(usage)
        result.append({
            "call_id": request["call_id"], "call_index": request.get("call_index"),
            "model": request.get("model"), "status_code": response.get("status_code"),
            "message_count": request.get("message_count"),
            "follows_tool_result": request.get("follows_tool_result"),
            "input_tokens": usage["prompt_tokens"], "output_tokens": usage["completion_tokens"],
            **cache_usage(response if not conflict else {}),
            "finish_reasons": response.get("finish_reasons"),
            "reported_tool_call_counts": response.get("tool_call_counts"),
            "usage_status": "conflicting_zero" if conflict else "measured" if all(v is not None for v in usage.values()) else "unavailable",
            "native_history_join": "unavailable; no message-order inference",
            "source": {"kind": "native_provider_summary", "request": request_source, "response": response_source},
        })
    return result


def valid_usage(usage):
    return isinstance(usage, dict) and all(
        type(usage.get(key)) is int and usage[key] >= 0
        for key in ("prompt_tokens", "completion_tokens")
    )



def valid_request_usage(row):
    usage = row.get("usage")
    if not valid_usage(usage):
        return False
    response = row.get("response") or {}
    generated = response.get("content") or response.get("reasoning_content") or response.get("tool_call_ids")
    return not (usage["completion_tokens"] == 0 and generated)


def read_capture(source, record):
    """Read complete or partial request evidence bound to one saved attempt."""
    source = source.observation_source(record)
    path = source.sidecar(".provider-capture.json")
    if path is None:
        return None
    raw = path.read_bytes()
    capture = json.loads(raw)
    if not isinstance(capture, dict):
        raise ValueError("Provider capture must be an object")
    identity = (record.get("metadata") or {}).get("execution_id")
    if (type(capture.get("schema_version")) is not int
        or capture.get("schema_version") != 1
        or capture.get("scope") != "single_workflow_provider_capture"
        or capture.get("result_sha256") != source.result_digest()
        or not isinstance(identity, str) or not identity or capture.get("execution_id") != identity
        or capture.get("task_id") != record["task_id"]
        or capture.get("sample_index") != record.get("sample_index", 0)
        or len(source.records(latest=False)) != 1):
        raise ValueError("Provider capture is not bound to this single attempt")
    rows = capture.get("requests")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Provider capture requests must be objects")
    ids = [row.get("call_id") for row in rows]
    if any(not isinstance(call, str) or not call for call in ids) or len(set(ids)) != len(ids):
        raise ValueError("Duplicate or missing provider call identity")
    for row in rows:
        if row.get("usage") is not None and not isinstance(row["usage"], dict):
            raise ValueError("Malformed provider usage")
        if not isinstance(row.get("request"), dict) or not isinstance(row["request"].get("messages"), list):
            raise ValueError("Provider request context is missing")
        if row.get("response") is not None and not isinstance(row["response"], dict):
            raise ValueError("Malformed provider response")
        if not isinstance(row["request"].get("model"), str) or not row["request"]["model"]:
            raise ValueError("Provider request model identity is missing")
        if any(not isinstance(message, dict) for message in row["request"]["messages"]):
            raise ValueError("Malformed provider context message")
    return {**capture, "provenance": {
        "source": "task_bound_provider_capture", "path": str(source.provenance_path(path)),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "complete": capture.get("complete") is True,
    }}


def _native_usage_matches(model, request):
    source = model.get("source") or {}
    native = source.get("native_token_usage") or {}
    if not isinstance(native, dict):
        return False
    cache = native.get("cache") or {}
    if not isinstance(cache, dict):
        return False
    counts = [native.get("input"), cache.get("read"), cache.get("write"), native.get("output")]
    usage = request.get("usage") or {}
    if any(type(value) is not int or value < 0 for value in counts):
        return False
    return (source.get("native_model_id") == request["request"].get("model")
            and sum(counts[:3]) == usage.get("prompt_tokens")
            and counts[3] == usage.get("completion_tokens"))



def _request_interval(request):
    start, end = request.get("started_at"), request.get("ended_at")
    domain = request.get("clock_domain")
    if (not isinstance(domain, str) or not domain
        or any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) for value in (start, end))
        or end < start):
        return {}
    return {"started_at": start, "ended_at": end, "duration_sec": end - start,
            "clock_domain": domain, "timing_scope": "provider_http_including_queue_and_transfer"}


def context_events(events, capture):
    """Join native events to actual contexts without using message order."""
    if capture is None:
        return events
    from collections import defaultdict
    by_call = defaultdict(list)
    for event in events:
        if event.get("kind") == "tool_call" and event.get("call_id"):
            by_call[event["call_id"]].append(event)
    tools = {call: group[0] for call, group in by_call.items() if len(group) == 1}
    models = [event for event in events if event.get("kind") == "model_response"]
    candidates = []
    for request in capture["requests"]:
        response = request.get("response") or {}
        raw_ids = response.get("tool_call_ids") or []
        if not isinstance(raw_ids, list) or any(not isinstance(call, str) for call in raw_ids):
            raise ValueError("Malformed captured tool call identities")
        call_ids = set(raw_ids)
        if len(call_ids) != len(raw_ids):
            continue
        matches = []
        for model in models:
            owned = {tool.get("call_id") for tool in tools.values()
                     if tool.get("parent_id") == model["id"]}
            text = "".join(out.get("content", "") for out in model.get("outputs", [])
                           if out.get("kind") == "text").strip()
            if call_ids and owned == call_ids:
                matches.append(model)
            elif (not call_ids and text and text == str(response.get("content") or "").strip()
                  and _native_usage_matches(model, request)):
                matches.append(model)
        if len(matches) == 1:
            candidates.append((request, matches[0], bool(call_ids)))
    # Repeated equivalent answers cannot assign multiple provider calls to one
    # native message. Leave ambiguity unavailable rather than choosing by order.
    from collections import Counter
    claims = Counter(model["id"] for _, model, _ in candidates)
    for request, model, direct_identity in candidates:
        if claims[model["id"]] != 1:
            continue
        body = request["request"]
        response = request.get("response") or {}
        input_ids = []
        for message in body["messages"]:
            call = message.get("tool_call_id")
            tool = tools.get(call) if isinstance(call, str) else None
            if message.get("role") != "tool" or tool is None:
                continue
            outputs = [out for out in tool.get("outputs", [])
                       if out.get("kind") == "tool_result" and out.get("content") == message.get("content")]
            input_ids.extend(out["id"] for out in outputs)
            returned = next((event for event in events if event["id"] == tool["id"] + ":receive"), None)
            if outputs and returned is not None:
                input_ids.extend(out["id"] for out in returned.get("outputs", [])
                                 if out.get("content") == message.get("content"))
        prompt_derivations = {}
        for message in body["messages"]:
            if message.get("role") != "user" or not isinstance(message.get("content"), str):
                continue
            candidates = [
                out for event in events
                if event.get("kind") == "message_send"
                and model.get("agent_id") and event.get("recipient") == model["agent_id"]
                for out in event.get("outputs", [])
                if out.get("content") == message["content"]
            ]
            if len(candidates) == 1:
                identity = candidates[0]["id"]
                input_ids.append(identity)
                # Exact prompt and recipient match, but the provider/native
                # response join itself has no shared native message ID.
                prompt_derivations[identity] = "protocol_derived"
        request_id = "provider-request:" + request["call_id"]
        response_id = request_id + ":response"
        events.append({
            "id": request_id, "kind": "model_request", "label": "Captured provider request",
            **_request_interval(request),
            "agent_id": model.get("agent_id"), "agent_label": model.get("agent_label"),
            "inputs": list(dict.fromkeys(input_ids)),
            "input_derivations": prompt_derivations,
            "outputs": [{"id": response_id, "kind": "response_payload", "content": response,
                         "source": {**capture["provenance"], "call_id": request["call_id"]}}],
            "request_messages": body["messages"],
            "source": {**capture["provenance"], "call_id": request["call_id"],
                       "request_messages": body["messages"],
                       "relationship": "native_tool_call_ids" if direct_identity else "unique_native_text_and_usage_equivalence"},
        })
        model.setdefault("inputs", []).append(response_id)
        if not direct_identity:
            model.setdefault("input_derivations", {})[response_id] = "protocol_derived"
        model["usage"] = dict(request["usage"]) if valid_request_usage(request) else {}
        model["usage_scope"] = "single provider call; already included in workflow totals"
        model.setdefault("source", {})["usage_provenance"] = {
            **capture["provenance"], "call_id": request["call_id"],
            "native_join": "native_tool_call_ids" if direct_identity else "protocol_derived_text_model_usage"}
        model.setdefault("source", {})["provider_call_id"] = request["call_id"]
        model["source"]["provider_join_kind"] = "native_tool_call_ids" if direct_identity else "protocol_derived_unique_text_and_usage_equivalence"
    return events
