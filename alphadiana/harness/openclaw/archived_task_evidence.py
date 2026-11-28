"""Read the retained OpenClaw task session without guessing tool causality."""

import hashlib
import json

from alphadiana.results.inspection.native_messages import json_text, message_events


def read_session(source, record):
    files = (record.get("artifact_manifest") or {}).get("files", {})
    terminal = record.get("agent_name") == "terminal_bench2_openclaw"
    key = "session_trace" if terminal else "openclaw_session"
    if key not in files:
        return None
    path = source.file(record, key)
    if terminal:
        retained = source.workspace_file(
            record, "/terminal_bench2/openclaw/session.jsonl"
        )
        if path != retained:
            raise ValueError("OpenClaw session is not bound to its task attempt")
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("OpenClaw session must contain native objects")
    if rows[0].get("type") != "session" or rows[0].get("version") != 3:
        raise ValueError("Unsupported OpenClaw session schema")
    native_id = rows[0].get("id")
    expected_id = (record.get("metadata") or {}).get("session_id")
    if not native_id or (expected_id and expected_id != native_id):
        raise ValueError("OpenClaw session identity disagrees with record")
    messages = [row for row in rows if row.get("type") == "message"]
    ids = [row.get("id") for row in messages]
    if not ids or any(not value for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or duplicate OpenClaw message identity")
    problem = str(record.get("problem") or "").strip()
    if not problem or not any(
        isinstance(row.get("message"), dict)
        and row["message"].get("role") == "user"
        and problem in json_text(row["message"].get("content"))
        for row in messages
    ):
        raise ValueError("OpenClaw session prompt does not match task")
    return rows, {
        "kind": "native_openclaw",
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "session_id": native_id,
    }


def native_events(record, evidence):
    return message_events(
        record,
        evidence["openclaw_native"],
        evidence["openclaw_provenance"],
        "openclaw_session",
        "message",
    )
