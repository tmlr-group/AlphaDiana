"""Identify native SWE-agent control exits without counting them as model turns."""

import hashlib
import json

from alphadiana.results.inspection.graph import common_events


def read_control(source, record):
    if (record.get("metadata") or {}).get("exit_status") != "exit_cost":
        return None
    path = source.workspace_file(record, "sweagent_trajectory.json")
    if path is None:
        return None
    raw = path.read_bytes()
    native = json.loads(raw)
    replay = native["replay_config"]
    if isinstance(replay, str):
        replay = json.loads(replay)
    if not isinstance(replay, dict) or not isinstance(replay.get("problem_statement"), dict):
        raise ValueError("Unsupported SWE-agent replay identity")
    expected = record["task_id"].removeprefix("swe_")
    if replay["problem_statement"]["id"] != expected:
        raise ValueError("SWE-agent trajectory task identity mismatch")
    history = native["history"]
    steps = native["trajectory"]
    normalized = record.get("trajectory", [])
    if (
        not isinstance(history, list) or not isinstance(steps, list)
        or not isinstance(native["info"], dict)
        or len(history) < 2 or len(history) != len(normalized) or not steps
        or not isinstance(steps[-1], dict)
        or any(not isinstance(item, dict) for item in history[-2:] + normalized[-2:])
    ):
        raise ValueError("SWE-agent native history does not match normalized history")
    last = steps[-1]
    if not (
        native["info"].get("exit_status") == "exit_cost"
        and last.get("response") == "Exit due to cost limit"
        and last.get("thought") == last["response"]
        and last.get("action") == ""
        and last.get("query") == [{}]
        and last.get("execution_time") == 0
        and history[-2].get("message_type") == "action"
        and not history[-2].get("tool_calls")
        and history[-2].get("content") == last["response"]
        and history[-1].get("message_type") == "observation"
    ):
        raise ValueError("Unsupported SWE-agent cost-exit evidence")
    for index, role in [(-2, "assistant"), (-1, "user")]:
        if (
            history[index].get("role") != role
            or normalized[index].get("role") != role
            or history[index].get("content") != normalized[index].get("content")
        ):
            raise ValueError("SWE-agent control history disagrees with record")
    return {
        "index": len(history) - 2,
        "kind": "native_sweagent_control",
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "task_id": expected,
    }


def native_events(record, evidence):
    events = common_events(record, evidence)
    if (record.get("metadata") or {}).get("exit_status") != "exit_cost":
        return events
    trajectory = evidence.get("trajectory", record.get("trajectory", []))
    candidates = [i for i, step in enumerate(trajectory) if step.get("role") == "assistant"]
    if not candidates:
        return events
    index = candidates[-1]
    step = trajectory[index]
    if step.get("content") != "Exit due to cost limit" or step.get("tool_calls"):
        return events
    event = next(item for item in events if item["id"] == f"step:{index}")
    control = evidence.get("sweagent_control")
    if not control or control["index"] != index:
        # An exit status alone cannot establish the origin of assistant text.
        event.update(kind="assistant_event", label="Assistant event with unresolved exit origin")
        event.setdefault("gaps", []).append("native_exit_identity_unavailable")
        return events
    event.update(kind="control_event", label="Native cost-limit exit")
    event["source"].update(control, field=f"native_sweagent.history[{index}]")
    observation = next(item for item in events if item["id"] == f"step:{index + 1}")
    observation.update(kind="control_observation", label="Native exit observation")
    observation["source"].update(control, field=f"native_sweagent.history[{index + 1}]")
    provenance = (record.get("metadata") or {}).get("token_usage_provenance") or {}
    captured = provenance.get("responses")
    observed = sum(item["kind"] == "model_response" for item in events)
    if (
        provenance.get("source") == "provider_response_usage"
        and provenance.get("complete") is True
        and isinstance(captured, int)
        and captured > observed
    ):
        event.setdefault("gaps", []).append("provider_responses_not_retained_in_native_history")
        event["source"].update(captured_responses=captured, observed_model_responses=observed)
    return events
