"""Read saved Harbor trial evidence for offline result analysis."""

import hashlib
import json
from pathlib import Path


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
    if not isinstance(result.get("task_id"), dict) or not isinstance(raw.get("agent"), dict):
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
            "outputs": [{"id": identity + ":message", "content": step.get("message", "")}],
        }
        if step.get("metrics"):
            event["usage"] = step["metrics"]
        if step.get("reasoning_content"):
            event["outputs"].append({
                "id": identity + ":reasoning", "kind": "reasoning",
                "content": step["reasoning_content"],
            })
        events.append(event)
        calls = step.get("tool_calls") or []
        results = (step.get("observation") or {}).get("results") or []
        if not calls and not results:
            continue
        if not isinstance(calls, list) or not isinstance(results, list):
            raise ValueError("Harbor calls and observations must be lists")
        batch = {
            "id": identity + ":batch", "kind": "tool_batch",
            "label": "Terminal command batch", "source": source,
            "inputs": [], "outputs": [],
        }
        events.append(batch)
        for index, call in enumerate(calls):
            if not isinstance(call, dict):
                raise ValueError("Harbor tool call must be an object")
            arguments = f"{identity}:arguments:{index}"
            event["outputs"].append({"id": arguments, "content": call.get("arguments")})
            batch["inputs"].append(arguments)
            events.append({
                "id": f"{identity}:call:{index}", "kind": "tool_call",
                "label": str(call.get("function_name") or "tool"),
                "parent_id": batch["id"], "inputs": [arguments], "outputs": [],
                "source": {**source, "native_call_id": call.get("tool_call_id")},
            })
        for index, result in enumerate(results):
            if not isinstance(result, dict):
                raise ValueError("Harbor observation must be an object")
            batch["outputs"].append({
                "id": f"{identity}:feedback:{index}", "kind": "tool_result",
                "content": result.get("content", ""), "source": source,
            })
        if results:
            batch["gaps"] = ["terminal_feedback_is_batch_scoped"]
    return events


def _read_pi_trace(source, record):
    from alphadiana.results.native_messages import json_text

    manifest = record.get("artifact_manifest") or {}
    if manifest.get("kind") != "harbor_external_read_only":
        return None
    metadata = record.get("metadata") or {}
    job = Path(metadata["harbor_job_dir"]).resolve()
    name = metadata["harbor_trial_name"]
    if not isinstance(name, str) or Path(name).name != name:
        raise ValueError("Invalid Pi trial name")
    trial = (job / name).resolve()
    if not trial.is_relative_to(job):
        raise ValueError("Pi trial escapes its job directory")

    def retained(key, relative):
        reference = manifest.get("files", {}).get(key)
        if (
            not isinstance(reference, dict)
            or reference.get("access") != "read_only_post_run"
        ):
            raise ValueError(f"Pi artifact is not declared read-only: {key}")
        path = Path(reference["path"]).resolve()
        if path != (trial / relative).resolve() or not path.is_relative_to(trial):
            raise ValueError(f"Pi artifact escapes its declared trial: {key}")
        content = source.file(record, key).read_bytes()
        if len(content) != reference.get("bytes") or hashlib.sha256(
            content
        ).hexdigest() != reference.get("sha256"):
            raise ValueError(f"Pi artifact content changed: {key}")
        return content

    result = json.loads(retained("harbor_trial_result", "result.json"))
    identity = record.get("response_json") or {}
    if (
        not isinstance(result, dict)
        or not identity.get("harbor_result_id")
        or not identity.get("task_checksum")
    ):
        raise ValueError("Pi trial identity is unavailable")
    if (
        result.get("id") != identity["harbor_result_id"]
        or result.get("task_checksum") != identity["task_checksum"]
        or result.get("trial_name") != name
    ):
        raise ValueError("Pi trial identity does not match record")
    native_task = result.get("task_id")
    if not isinstance(native_task, dict) or native_task.get("path") != (
        record.get("task_metadata") or {}
    ).get("task_dir"):
        raise ValueError("Pi native task does not match record")
    content = retained("pi_jsonl", "agent/pi.jsonl")
    rows = [json.loads(line) for line in content.splitlines() if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("Pi events must be objects")
    user_messages = [
        row.get("message") for row in rows if row.get("type") == "message_end"
    ]
    problem = record.get("problem")
    if not problem or not any(
        isinstance(message, dict)
        and message.get("role") == "user"
        and problem.strip() in json_text(message.get("content"))
        for message in user_messages
    ):
        raise ValueError("Pi prompt does not match recorded task")
    return rows, {
        "kind": "native_pi_harbor",
        "sha256": hashlib.sha256(content).hexdigest(),
        "trial_id": result["id"],
    }


def _pi_native_events(record, evidence):
    from alphadiana.results.native_messages import message_events

    return message_events(
        record,
        evidence["pi_native"],
        evidence["pi_provenance"],
        "pi_jsonl",
        "message_end",
    )


def read_saved_evidence(source, record):
    """Return saved evidence and its event reader for a supported Harbor agent."""
    agent = record.get("agent_name")
    if agent == "terminus2":
        native = read_trajectory(source, record)
        if native is not None:
            trajectory, provenance = native
            return {
                "harbor_native": trajectory,
                "harbor_provenance": provenance,
            }, native_events
    elif agent == "terminal_bench2_pi_harbor":
        native = _read_pi_trace(source, record)
        if native is not None:
            rows, provenance = native
            return {
                "pi_native": rows,
                "pi_provenance": provenance,
            }, _pi_native_events
    return None
