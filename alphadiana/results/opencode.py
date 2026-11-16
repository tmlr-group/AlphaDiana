"""Task-bound OpenCode event files shared by usage and information-flow readers."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


def read_session(source, record):
    files = (record.get("artifact_manifest") or {}).get("files", {})
    if record.get("agent_name") == "terminal_bench2_opencode":
        key = "/terminal_bench2/opencode/opencode_session.jsonl"
        path = source.workspace_file(record, key)
        prompt = source.workspace_file(record, "/terminal_bench2/opencode/TASK.md")
    else:
        key = "opencode_output"
        if not files.get(key):
            reference = files.get("response_stream")
            if (
                not isinstance(reference, str)
                or Path(reference).name != "opencode_output.jsonl"
            ):
                return None
            key = "response_stream"
        path = source.file(record, key)
        prompt = source.file(record, "prompt_text")
    if path is None:
        return None
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("OpenCode session rows must be objects")
    evidence = {
        "source": "opencode_output",
        "artifact_key": key,
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    problem = str(record.get("problem") or "").strip()
    if (
        prompt is None
        or not problem
        or problem not in prompt.read_text(encoding="utf-8")
    ):
        return [], dict(evidence, missing="task_identity_unverified")
    evidence["prompt_sha256"] = hashlib.sha256(prompt.read_bytes()).hexdigest()
    sessions = {row.get("sessionID") for row in rows}
    expected = (record.get("metadata") or {}).get("session_id")
    if len(sessions) != 1 or not all(sessions) or (expected and sessions != {expected}):
        return [], dict(evidence, missing="session_identity_unverified")
    evidence["task_identity_verified"] = True
    return rows, evidence


def apply_native_interval(event, start_ms, end_ms, provenance, scope):
    """Native OpenCode uses one wall clock within this captured runtime artifact."""
    valid = all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in (start_ms, end_ms))
    if not valid or end_ms < start_ms:
        if start_ms is not None or end_ms is not None:
            event.setdefault("gaps", []).append("native_interval_incomplete_or_invalid")
        return
    event.update(started_at=start_ms / 1000, ended_at=end_ms / 1000,
                 duration_sec=(end_ms - start_ms) / 1000, timing_scope=scope)
    if provenance.get("sha256"):
        event["clock_domain"] = "opencode.native_wall_ms:" + provenance["sha256"]
        event["timing_source"] = {"unit": "milliseconds", "scope": "same captured native runtime", **provenance}


def native_events(record, evidence):
    """Project explicit message ownership and tool inputs/results, never list order."""
    rows = evidence["opencode_native"]
    provenance = evidence["opencode_provenance"]
    models, tools, seen, calls = {}, [], set(), set()
    starts, finishes = {}, {}
    for row in rows:
        part = row.get("part") or {}
        identity, message = part.get("id"), part.get("messageID")
        if (
            not identity
            or identity in seen
            or not message
            or part.get("sessionID") != row.get("sessionID")
        ):
            raise ValueError(
                "Missing, duplicated or inconsistent native OpenCode event identity"
            )
        seen.add(identity)
        source = {**provenance, "native_event_id": identity, "message_id": message}
        model = models.setdefault(
            message,
            {
                "id": "model:" + message,
                "kind": "model_response",
                "label": "Model response",
                "outputs": [],
                "source": source,
            },
        )
        if row["type"] == "step_start":
            starts.setdefault(message, []).append(row.get("timestamp"))
        if row["type"] == "step_finish":
            finishes.setdefault(message, []).append(row.get("timestamp"))
            if "usage" in model:
                raise ValueError("Multiple usage records for one native message")
            model["usage"] = part.get("tokens", {})
        elif row["type"] in {"text", "reasoning"}:
            model["outputs"].append(
                {
                    "id": identity + ":text",
                    "content": part.get("text", ""),
                    "kind": row["type"],
                    "source": source,
                }
            )
        elif row["type"] == "tool_use":
            call = part.get("callID")
            if not call or call in calls:
                raise ValueError("Missing or duplicated native tool call ID")
            calls.add(call)
            state = part.get("state") or {}
            argument = call + ":arguments"
            model["outputs"].append(
                {"id": argument, "content": state.get("input"), "source": source}
            )
            tool = {
                "id": "tool:" + call,
                "kind": "tool_call",
                "call_id": call,
                "label": part.get("tool", "tool"),
                "parent_id": model["id"],
                "inputs": [argument],
                "outputs": [],
                "status": state.get("status"),
                "source": source,
            }
            if "output" in state or "error" in state:
                tool["outputs"].append(
                    {
                        "id": call + ":result",
                        "kind": "tool_result",
                        "content": state.get("output", state.get("error")),
                        "source": source,
                    }
                )
            else:
                tool["gaps"] = ["native_tool_result_unavailable"]
            timing = state.get("time") or {}
            apply_native_interval(tool, timing.get("start"), timing.get("end"), provenance, "native_tool_execution")
            tools.append(tool)
    for message, model in models.items():
        left, right = starts.get(message, []), finishes.get(message, [])
        if len(left) == len(right) == 1:
            apply_native_interval(model, left[0], right[0], provenance, "native_agent_turn_including_tools")
        elif left or right:
            model.setdefault("gaps", []).append("native_turn_interval_not_unambiguous")
    return [*models.values(), *tools]
