"""Read retained Terminus2 ATIF evidence without starting Harbor."""

import hashlib
import json


def _read_json_with_digest(path):
    content = path.read_bytes()
    return json.loads(content.decode("utf-8")), hashlib.sha256(content).hexdigest()


def read_trajectory(source, record):
    trajectory_path = source.workspace_file(record, "harbor_trajectory.json")
    result_path = source.workspace_file(record, "harbor_result.json")
    if trajectory_path is None or result_path is None:
        return None
    raw, trajectory_digest = _read_json_with_digest(trajectory_path)
    result, result_digest = _read_json_with_digest(result_path)
    if not isinstance(raw, dict) or not isinstance(result, dict):
        raise ValueError("Harbor evidence must contain objects")
    if raw.get("schema_version") != "ATIF-v1.7":
        raise ValueError("Unsupported Harbor trajectory schema")
    if not isinstance(result.get("task_id"), dict) or not isinstance(
        raw.get("agent"), dict
    ):
        raise ValueError("Harbor task and agent identities must be objects")
    expected = (record.get("task_metadata") or {}).get("task_dir")
    if not expected or (result.get("task_id") or {}).get("path") != expected:
        raise ValueError("Harbor task identity does not match record")
    if (raw.get("agent") or {}).get("name") != "terminus-2":
        raise ValueError("Harbor trajectory is not from Terminus2")
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("Harbor trajectory has no steps")
    identities = []
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("step_id"), int):
            raise ValueError("Harbor step must have an integer ID")
        identities.append(step["step_id"])
    if len(set(identities)) != len(identities):
        raise ValueError("Duplicate Harbor step identity")
    problem = record.get("problem")
    if not problem or not any(
        step.get("source") == "user" and problem in str(step.get("message", ""))
        for step in steps
    ):
        raise ValueError("Harbor prompt does not contain the recorded task")
    return raw, {
        "kind": "native_harbor_atif",
        "sha256": trajectory_digest,
        "result_sha256": result_digest,
        "session_id": raw.get("session_id"),
        "attribution": "native step owns command batch and terminal observation",
    }


def native_events(record, evidence):
    events = []
    for step in evidence["harbor_native"]["steps"]:
        identity = f"harbor:{step['step_id']}"
        source = {**evidence["harbor_provenance"], "native_event_id": step["step_id"]}
        event = {
            "id": identity,
            "kind": "model_response" if step.get("source") == "agent" else "message",
            "label": str(step.get("source", "unknown")),
            "source": source,
            "timestamp": step.get("timestamp"),
            "outputs": [
                {"id": identity + ":message", "content": step.get("message", "")}
            ],
        }
        if step.get("metrics"):
            event["usage"] = step["metrics"]
        if step.get("reasoning_content"):
            event["outputs"].append(
                {
                    "id": identity + ":reasoning",
                    "kind": "reasoning",
                    "content": step["reasoning_content"],
                }
            )
        events.append(event)
        calls = step.get("tool_calls") or []
        results = (step.get("observation") or {}).get("results") or []
        if not calls and not results:
            continue
        if not isinstance(calls, list) or not isinstance(results, list):
            raise ValueError("Harbor calls and observations must be lists")
        batch = {
            "id": identity + ":batch",
            "kind": "tool_batch",
            "label": "Terminal command batch",
            "source": source,
            "inputs": [],
            "outputs": [],
        }
        events.append(batch)
        for index, call in enumerate(calls):
            if not isinstance(call, dict):
                raise ValueError("Harbor tool call must be an object")
            arguments = f"{identity}:arguments:{index}"
            event["outputs"].append({"id": arguments, "content": call.get("arguments")})
            batch["inputs"].append(arguments)
            events.append(
                {
                    "id": f"{identity}:call:{index}",
                    "kind": "tool_call",
                    "label": str(call.get("function_name") or "tool"),
                    "parent_id": batch["id"],
                    "inputs": [arguments],
                    "outputs": [],
                    "source": {**source, "native_call_id": call.get("tool_call_id")},
                }
            )
        for index, result in enumerate(results):
            if not isinstance(result, dict):
                raise ValueError("Harbor observation must be an object")
            batch["outputs"].append(
                {
                    "id": f"{identity}:feedback:{index}",
                    "kind": "tool_result",
                    "content": result.get("content", ""),
                    "source": source,
                }
            )
        if results:
            batch["gaps"] = ["terminal_feedback_is_batch_scoped"]
    return events


def read_saved_evidence(source, record):
    """Return the Terminus2 evidence and its event projector."""
    native = read_trajectory(source, record)
    if native is None:
        return None
    trajectory, provenance = native
    return {
        "harbor_native": trajectory,
        "harbor_provenance": provenance,
    }, native_events
