"""Project completed structured native messages using explicit tool identities."""

from alphadiana.results.inspection.graph import common_events


def json_text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        str(part.get("text", "")) for part in content if isinstance(part, dict)
    )


def message_events(record, rows, provenance, field, event_type):
    trajectory = []
    for index, row in enumerate(rows):
        if row.get("type") != event_type:
            continue
        message = row.get("message")
        if not isinstance(message, dict):
            raise ValueError("Native event must contain a message")
        role = message.get("role")
        content = message.get("content", [])
        if not isinstance(content, list) or not all(
            isinstance(part, dict) for part in content
        ):
            raise ValueError("Native message content must be structured blocks")
        step = {
            "role": "tool" if role == "toolResult" else role,
            "content": [
                part
                for part in content
                if part.get("type") not in {"thinking", "toolCall"}
            ],
            "native_event_id": index,
        }
        if message.get("timestamp") is not None:
            step["timestamp"] = message["timestamp"] / 1000
        if role == "assistant":
            step["type"] = "model_response"
            step["thinking"] = "\n".join(
                str(part.get("thinking", ""))
                for part in content
                if part.get("type") == "thinking"
            )
            step["tool_calls"] = [
                {
                    "id": part.get("id"),
                    "tool": part.get("name"),
                    "input": part.get("arguments"),
                }
                for part in content
                if part.get("type") == "toolCall"
            ]
            if message.get("usage"):
                # Pi's local price configuration can report zero cost. Retain
                # measured token counters without treating that as billed USD.
                step["usage"] = {
                    key: value
                    for key, value in message["usage"].items()
                    if key != "cost"
                }
        elif role == "toolResult":
            step.update(type="tool_result", tool_call_id=message.get("toolCallId"))
            if "isError" in message:
                step["status"] = "error" if message["isError"] else "completed"
        trajectory.append(step)
    events = common_events(record, {"trajectory": trajectory})
    for event in events:
        source = event["source"]
        source.update(provenance, field=f"{field}[{source['native_event_id']}].message")
        usage = event.get("usage") or {}
        if (
            event["kind"] == "model_response"
            and usage
            and all(usage.get(key) == 0 for key in ("input", "output", "totalTokens"))
            and any(output.get("content") for output in event["outputs"])
        ):
            event.pop("usage", None)
            source["reported_usage"] = usage
            event.setdefault("gaps", []).append("native_zero_usage_unavailable")
        if event["kind"] == "tool_call":
            for output in event["outputs"]:
                output["kind"] = "tool_result"
    return events
