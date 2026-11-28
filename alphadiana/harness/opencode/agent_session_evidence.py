"""Task-bound native OpenCode SQLite exports; never infer agents from turn order."""

import hashlib
import json
from collections import defaultdict

from alphadiana.harness.opencode.event_evidence import apply_native_interval
from alphadiana.harness.opencode.event_evidence import native_events as project_parts


def read_sessions(source, record):
    source = source.observation_source(record)
    path = source.sidecar(".agent-sessions.json")
    if path is None:
        return None
    raw = path.read_bytes()
    bundle = json.loads(raw)
    if not isinstance(bundle, dict):
        raise ValueError("Native session bundle must be an object")
    for name in ("session", "message", "part"):
        if not isinstance(bundle.get(name), list) or not all(isinstance(row, dict) for row in bundle[name]):
            raise ValueError(f"Native {name} rows must be objects")
    metadata = record.get("metadata") or {}
    if (bundle.get("schema") != "opencode_agent_sessions.v1"
        or bundle.get("native_version") != "1.3.2"
        or not metadata.get("execution_id") or not metadata.get("session_id")
        or bundle.get("result_sha256") != source.result_digest()
        or bundle.get("execution_id") != metadata["execution_id"]
        or bundle.get("root_session_id") != metadata["session_id"]
        or bundle.get("task_id") != record["task_id"]
        or bundle.get("sample_index") != record.get("sample_index", 0)):
        raise ValueError("OpenCode agent sessions do not match this result/task/execution")
    sessions = bundle.get("session", [])
    ids = [row.get("id") for row in sessions]
    if not ids or any(not isinstance(key, str) or not key for key in ids) or len(ids) != len(set(ids)):
        raise ValueError("Missing or duplicate native session identity")
    root = bundle["root_session_id"]
    by_id = {row["id"]: row for row in sessions}
    if root not in by_id or by_id[root].get("parent_id"):
        raise ValueError("Invalid native root session")
    for row in sessions:
        current, seen = row["id"], set()
        while current != root:
            if current in seen or current not in by_id:
                raise ValueError("Unrelated or cyclic native child session")
            seen.add(current)
            current = by_id[current].get("parent_id")
    messages = bundle.get("message", [])
    message_ids = [row.get("id") for row in messages]
    if any(not key for key in message_ids) or len(set(message_ids)) != len(message_ids):
        raise ValueError("Invalid native message identity")
    message_by_id = {row["id"]: row for row in messages}
    for row in messages:
        if row.get("session_id") not in by_id or not isinstance(row.get("data"), dict):
            raise ValueError("Message is not bound to a native session")
        for key, value in [("id", row["id"]), ("sessionID", row["session_id"])]:
            if key in row["data"] and row["data"][key] != value:
                raise ValueError("Embedded native message identity disagrees with database columns")
    parts = bundle.get("part", [])
    part_ids = set()
    for row in parts:
        message = message_by_id.get(row.get("message_id"))
        if not row.get("id") or row["id"] in part_ids or not message or row.get("session_id") != message["session_id"] or not isinstance(row.get("data"), dict):
            raise ValueError("Part identity or message/session binding is invalid")
        part_ids.add(row["id"])
        for key, value in [("id", row["id"]), ("messageID", row["message_id"]), ("sessionID", row["session_id"])]:
            if key in row["data"] and row["data"][key] != value:
                raise ValueError("Embedded native part identity disagrees with database columns")
    problem = str(record.get("problem") or "").strip()
    if not problem or not any(row["session_id"] == root and message_by_id[row["message_id"]]["data"].get("role") == "user" and problem in str(row["data"].get("text", "")) for row in parts):
        raise ValueError("Root session does not contain this task prompt")
    return bundle, {"kind": "native_opencode_database_export", "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(), "database_sha256": bundle.get("database_sha256"),
        "root_session_id": root, "task_identity_verified": True}


def native_events(record, evidence):
    bundle, provenance = evidence["opencode_agent_sessions"], evidence["opencode_agent_provenance"]
    messages = {row["id"]: row for row in bundle["message"]}
    parts = defaultdict(list)
    for row in bundle["part"]:
        parts[row["message_id"]].append(row)
    rows = []
    for message in bundle["message"]:
        if message["data"].get("role") != "assistant":
            continue
        for part in parts[message["id"]]:
            data = dict(part["data"], id=part["id"], messageID=message["id"], sessionID=message["session_id"])
            kind = {"tool": "tool_use", "step-finish": "step_finish", "step-start": "step_start"}.get(data.get("type"), data.get("type"))
            rows.append({"type": kind, "sessionID": message["session_id"], "part": data})
    events = project_parts(record, {"opencode_native": rows, "opencode_provenance": provenance})
    models = {event["source"]["message_id"]: event for event in events if event["kind"] == "model_response"}
    for event in events:
        info = messages[event["source"]["message_id"]]
        agent = info["data"].get("agent")
        event["session_id"] = info["session_id"]
        if event["kind"] == "model_response":
            event["source"]["native_model_id"] = info["data"].get("modelID")
            event["source"]["native_token_usage"] = info["data"].get("tokens")
            timing = info["data"].get("time") or {}
            apply_native_interval(event, timing.get("created"), timing.get("completed"), provenance, "native_assistant_message_including_tools")
        if isinstance(agent, str) and agent:
            event.update(agent_id=info["session_id"] + "/" + agent, agent_label=agent)
        else:
            event.setdefault("gaps", []).append("native_agent_identity_unavailable")
    users = {}
    for message in bundle["message"]:
        if message["data"].get("role") != "user":
            continue
        text = "\n".join(str(part["data"].get("text", "")) for part in parts[message["id"]] if part["data"].get("type") == "text")
        if not text:
            continue
        event = {"id": "request:" + message["id"], "kind": "message", "label": "Retained user message", "outputs": [{"id": "prompt:" + message["id"], "content": text}], "source": {**provenance, "message_id": message["id"]}}
        users[message["id"]] = event
        events.append(event)
    for mid, event in models.items():
        parent = messages[mid]["data"].get("parentID")
        if parent in users and messages[parent]["session_id"] == messages[mid]["session_id"]:
            event.setdefault("inputs", []).append("prompt:" + parent)
    sessions = {s["id"]: s for s in bundle["session"]}
    for tool in list(events):
        if tool["kind"] != "tool_call" or tool["label"] != "task":
            continue
        part = next(part for part in bundle["part"] if part["id"] == tool["source"]["native_event_id"])
        state = part["data"].get("state") or {}
        child = (state.get("metadata") or {}).get("sessionId")
        prompt = (state.get("input") or {}).get("prompt")
        recipients = [user for mid, user in users.items() if messages[mid]["session_id"] == child and user["outputs"][0]["content"].strip() == str(prompt or "").strip()]
        child_models = [model for mid, model in models.items() if messages[mid]["session_id"] == child]
        child_agents = {(m.get("agent_id"), m.get("agent_label")) for m in child_models if m.get("agent_id")}
        if child not in sessions or sessions[child].get("parent_id") != tool["session_id"] or len(recipients) != 1 or len(child_agents) != 1 or not tool.get("agent_id"):
            tool.setdefault("gaps", []).append("delegation_recipient_not_verified")
            continue
        # Native task/session identity plus the exact delegated user message
        # establishes nesting, not independent parallel work during the wait.
        delegated_message = recipients[0]["source"]["message_id"]
        for mid, child_model in models.items():
            if child_model.get("agent_id") and messages[mid]["session_id"] == child and messages[mid]["data"].get("parentID") == delegated_message:
                child_model["parent_id"] = tool["id"]
        receiver, receiver_label = next(iter(child_agents))
        sender, sender_label = tool["agent_id"], tool["agent_label"]
        source = {**tool["source"], "child_session_id": child, "relationship": "native_task_session_id_and_exact_prompt"}
        send_id = tool["id"] + ":send"
        transfer = send_id + ":content"
        events.append({"id": send_id, "kind": "message_send", "label": "Send to " + receiver_label,
            "agent_id": sender, "agent_label": sender_label, "sender": sender, "sender_label": sender_label,
            "recipient": receiver, "recipient_label": receiver_label, "depends_on": [tool["id"]],
            "outputs": [{"id": transfer, "content": prompt, "kind": "agent_message"}], "source": source})
        recipients[0].setdefault("inputs", []).append(transfer)
        result = str(state.get("output") or "")
        matches = []
        for child_model in child_models:
            outputs = [out for out in child_model["outputs"] if out.get("kind") == "text" and str(out.get("content") or "").strip()]
            text = "\n".join(out["content"] for out in outputs).strip()
            if text and text in result:
                matches.append((child_model, outputs))
        if len(matches) == 1:
            model, outputs = matches[0]
            events.append({"id": tool["id"] + ":receive", "kind": "message_receive", "label": "Return from " + receiver_label,
                "agent_id": sender, "agent_label": sender_label, "sender": receiver, "sender_label": receiver_label,
                "recipient": sender, "recipient_label": sender_label, "inputs": [out["id"] for out in outputs],
                "outputs": [{"id": tool["id"] + ":received-content", "content": result, "kind": "agent_message"}],
                "source": {**source, "relationship": "native_task_return_with_unique_exact_child_text"},
                "gaps": ["receiving_provider_context_unavailable"]})
        else:
            tool.setdefault("gaps", []).append("delegation_return_not_unambiguously_matched")
    from alphadiana.results.inspection.provider_capture import context_events

    events = context_events(events, evidence.get("provider_capture"))
    if evidence.get("provider_capture") is not None:
        # A receiving context gap is removed only when a tool output is actually
        # present under the same call ID in a retained provider input message.
        consumed = {value for event in events if event.get("kind") == "model_request"
                    and event.get("source", {}).get("call_id") for value in event.get("inputs", [])}
        for event in events:
            if event.get("kind") == "message_receive" and any(out["id"] in consumed for out in event.get("outputs", [])):
                event["gaps"] = [gap for gap in event.get("gaps", []) if gap != "receiving_provider_context_unavailable"]
    return events
