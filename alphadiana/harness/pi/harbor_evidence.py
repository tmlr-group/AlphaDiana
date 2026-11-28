"""Validate and project a retained Pi Harbor trial without starting its runtime."""

import hashlib
import json
from pathlib import Path


def read_trace(source, record):
    from alphadiana.results.inspection.native_messages import json_text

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
    from alphadiana.results.inspection.native_messages import message_events

    return message_events(
        record,
        evidence["pi_native"],
        evidence["pi_provenance"],
        "pi_jsonl",
        "message_end",
    )


def read_saved_evidence(source, record):
    """Return the Pi Harbor evidence and its event projector."""
    native = read_trace(source, record)
    if native is None:
        return None
    rows, provenance = native
    return {
        "pi_native": rows,
        "pi_provenance": provenance,
    }, _pi_native_events
