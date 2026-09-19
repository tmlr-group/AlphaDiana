#!/usr/bin/env python3
"""Prepare, run and check fixed-span six-class human alignment on a800.

Only `run` contacts Codex. Preparation reads the existing SQLite database in a
read-only transaction; reference labels never enter the model's prompt. This
adapter deliberately does not resegment or infer full trajectories from excerpts.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
LABELS = (
    "Understanding",
    "Planning",
    "Reasoning",
    "Tool Use",
    "Verification",
    "Finalization",
)
FORMAT = "alphadiana-action-audit-v1"
# Adapted from the tool-disabled transport in the issue87 annotation runner;
# no error-taxonomy schema, A/B/C routing, or label-repair loop is imported.
DISABLED = (
    "shell_tool",
    "multi_agent",
    "apps",
    "plugins",
    "hooks",
    "browser_use",
    "computer_use",
    "image_generation",
    "view_image",
    "remote_plugin",
    "memories",
    "skill_search",
    "sleep_tool",
    "shell_snapshot",
    "workspace_dependencies",
    "unbounded_connection_retries",
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()


def write_new(path: Path, data: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic, exclusive publication on the Linux filesystem: never expose a
        # half-written result or overwrite a previously accepted one.
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    write_new(path, json_bytes(value))


def load_json(path: Path):
    return json.loads(path.read_bytes())


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def secret_signals(text: str) -> bool:
    return bool(
        re.search(
            r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
            r"\b(?:sk-(?:proj-|svcacct-)?|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{30,}|"
            r"(?i:Bearer)\s+[A-Za-z0-9_.-]{30,}",
            text,
        )
    )


def snapshot_database(path: Path) -> dict:
    """Take one logical snapshot, including incomplete responses, without writes."""
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        snapshot = {}
        for table, order in (
            ("items", "item_id"),
            ("gold_hidden", "item_id"),
            ("annotators", "annotator_id"),
            ("blind_set", "item_id"),
            ("item_order", "annotator_id,position"),
            ("annotations", "annotator_id,item_id"),
        ):
            snapshot[table] = [
                dict(row)
                for row in con.execute(f"SELECT * FROM {table} ORDER BY {order}")
            ]
    return snapshot


def validate_snapshot(snapshot: dict, expected_items: int) -> dict:
    items = {r["item_id"]: r for r in snapshot["items"]}
    if len(items) != expected_items or len(items) != len(snapshot["items"]):
        raise ValueError(f"Expected {expected_items} unique items, found {len(items)}")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in items):
        raise ValueError("Unsafe item ID")
    for row in items.values():
        if not isinstance(row["full_text"], str) or not row["full_text"].strip():
            raise ValueError(f"Empty target: {row['item_id']}; no silent exclusions")
        for field in ("context_text", "following_text"):
            if row[field] is not None and not isinstance(row[field], str):
                raise ValueError(f"Non-text context: {row['item_id']}")
    raters = [r["annotator_id"] for r in snapshot["annotators"]]
    if len(raters) != len(set(raters)) or len(raters) < 2:
        raise ValueError("Need unique registered human raters")
    blind = {r["item_id"] for r in snapshot["blind_set"]}
    if not blind or not blind < set(items):
        raise ValueError("Invalid blind/verify assignment")
    assigned = set()
    positions = set()
    for row in snapshot["item_order"]:
        pair = (row["annotator_id"], row["item_id"])
        position = (row["annotator_id"], row["position"])
        if (
            pair in assigned
            or position in positions
            or pair[0] not in raters
            or pair[1] not in items
            or type(row["position"]) is not int
            or not 0 <= row["position"] < len(items)
            or (row["position"] < len(blind)) != (pair[1] in blind)
        ):
            raise ValueError("Inconsistent original UI assignment")
        assigned.add(pair)
        positions.add(position)
    if len(assigned) != len(items) * len(raters):
        raise ValueError("Original assignment is incomplete")
    old = {r["item_id"]: r["action_pred"] for r in snapshot["gold_hidden"]}
    if set(old) != set(items) or any(label not in LABELS for label in old.values()):
        raise ValueError("Invalid legacy machine-label table")
    seen = set()
    completed = Counter()
    for row in snapshot["annotations"]:
        pair = (row["annotator_id"], row["item_id"])
        mode = "blind" if pair[1] in blind else "verify"
        if pair not in assigned or pair in seen or row["mode"] != mode:
            raise ValueError("Annotation does not match original UI assignment")
        seen.add(pair)
        if row["uncertain"] not in (0, 1, None) or row["agreed"] not in (0, 1, None):
            raise ValueError("Invalid human response flags")
        if row["label"] in (None, ""):
            continue
        if row["label"] not in LABELS:
            raise ValueError("Unknown human label")
        if mode == "verify":
            if row["agreed"] is None or bool(row["agreed"]) != (
                row["label"] == old[pair[1]]
            ):
                raise ValueError("Verify choice disagrees with stored label")
        completed[f"{pair[0]}/{mode}"] += 1
    return {
        "items": len(items),
        "blind_items": len(blind),
        "verify_items": len(items) - len(blind),
        "raters": raters,
        "completed_human_records": sum(completed.values()),
        "missing_human_records": len(assigned) - sum(completed.values()),
        "completed_by_rater_phase": dict(sorted(completed.items())),
    }


def request_for(row: dict) -> dict:
    # Exact UI text only. No outcome/model/harness, human response, phase, legacy
    # prediction, classifier rule, or inferred full-trajectory context is exposed.
    return {
        "before_context": row["context_text"] or "",
        "actions": [{"action_id": row["item_id"], "text": row["full_text"]}],
        "after_context": row["following_text"] or "",
    }


def prepare(db: Path, root: Path, expected_items: int = 120) -> dict:
    source_before = digest(db.read_bytes())
    snapshot = snapshot_database(db)
    counts = validate_snapshot(snapshot, expected_items)
    instructions = (HERE / "PROMPT.md").read_bytes()
    requests = {r["item_id"]: json_bytes(request_for(r)) for r in snapshot["items"]}
    if secret_signals(instructions.decode()) or any(
        secret_signals(v.decode()) for v in requests.values()
    ):
        raise ValueError(
            "Potential credential in input; inspect privately before upload"
        )
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / "requests").mkdir(mode=0o700)
    (root / "responses").mkdir(mode=0o700)
    (root / "attempts").mkdir(mode=0o700)
    files = {"reference.json": json_bytes(snapshot), "instructions.md": instructions}
    for item_id, data in requests.items():
        files[f"requests/{item_id}.json"] = data
    for filename, data in files.items():
        write_new(root / filename, data)
    manifest = {
        "format": FORMAT,
        "created_utc": utc_now(),
        "source_database": str(db.resolve()),
        "source_database_sha256_before": source_before,
        "source_database_sha256_after": digest(db.read_bytes()),
        "source_snapshot_sha256": digest(files["reference.json"]),
        "counts": counts,
        "item_ids": sorted(requests),
        "files": {key: digest(data) for key, data in files.items()},
        "code_sha256": {
            name: digest((HERE / name).read_bytes())
            for name in ("audit.py", "agreement.py")
        },
        "evidence_mode": "original_human_ui_fixed_span",
        "max_request_utf8_bytes": max(map(len, requests.values())),
        "scope": "Fixed-span classifier alignment, not segmentation validation",
    }
    write_json(root / "manifest.json", manifest)
    return manifest


def checked_manifest(root: Path) -> dict:
    manifest = load_json(root / "manifest.json")
    if manifest["format"] != FORMAT:
        raise ValueError("Unsupported run format")
    for filename, expected in manifest["files"].items():
        path = (root / filename).resolve()
        if (
            not path.is_relative_to(root.resolve())
            or digest(path.read_bytes()) != expected
        ):
            raise ValueError(f"Frozen input changed: {filename}")
    for name, expected in manifest["code_sha256"].items():
        if (
            name not in ("audit.py", "agreement.py")
            or digest((HERE / name).read_bytes()) != expected
        ):
            raise ValueError(
                "Code changed; preserve this run and prepare a new version"
            )
    return manifest


def validate_response(value: dict, item_id: str) -> str:
    if not isinstance(value, dict) or set(value) != {"actions"}:
        raise ValueError("Expected only the actions object")
    actions = value["actions"]
    if not isinstance(actions, list) or len(actions) != 1:
        raise ValueError("Expected exactly one fixed target action")
    row = actions[0]
    if (
        not isinstance(row, dict)
        or set(row) != {"action_id", "label"}
        or row["action_id"] != item_id
        or row["label"] not in LABELS
    ):
        raise ValueError("Invalid ID or category")
    return row["label"]


def accepted_response(root: Path, item_id: str, manifest: dict) -> str:
    response = root / "responses" / f"{item_id}.json"
    saved = load_json(response)
    record = saved["receipt"]
    if (
        record["request_sha256"] != manifest["files"][f"requests/{item_id}.json"]
        or record["status"] != "valid"
        or record["response_sha256"] != digest(json_bytes(saved["annotation"]))
        or record["settings_sha256"] != digest((root / "execution.json").read_bytes())
    ):
        raise ValueError("Accepted response provenance changed")
    return validate_response(saved["annotation"], item_id)


def status(root: Path) -> dict:
    manifest = checked_manifest(root)
    groups = {
        "valid": [],
        "not_run": [],
        "attempted_without_response": [],
        "invalid": [],
    }
    for item_id in manifest["item_ids"]:
        if (root / "responses" / f"{item_id}.json").exists():
            try:
                accepted_response(root, item_id, manifest)
                groups["valid"].append(item_id)
            except (ValueError, KeyError, OSError, TypeError):
                groups["invalid"].append(item_id)
        elif list((root / "attempts" / item_id).glob("attempt-*")):
            groups["attempted_without_response"].append(item_id)
        else:
            groups["not_run"].append(item_id)
    return {
        "counts": {k: len(v) for k, v in groups.items()},
        "item_ids": groups,
        "complete": len(groups["valid"]) == len(manifest["item_ids"]),
    }


@contextmanager
def run_lock(root: Path):
    with (root / ".run.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another operator is running this assignment") from exc
        yield


def response_schema() -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["actions"],
        "properties": {
            "actions": {
                "type": "array",
                "minItems": 1,
                "maxItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["action_id", "label"],
                    "properties": {
                        "action_id": {"type": "string"},
                        "label": {"type": "string", "enum": list(LABELS)},
                    },
                },
            }
        },
    }


def codex_command(binary: str, attempt: Path, settings: dict) -> list[str]:
    command = [
        binary,
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "--ephemeral",
        "--skip-git-repo-check",
        "-C",
        str(attempt),
        "-s",
        "read-only",
        "-m",
        settings["model"],
        "-c",
        'model_provider="openai"',
        "-c",
        "model_reasoning_effort=" + json.dumps(settings["effort"]),
        "-c",
        "model_instructions_file=" + json.dumps(str(attempt / "instructions.md")),
        "-c",
        'web_search="disabled"',
        "-c",
        "project_doc_max_bytes=0",
        "-c",
        'approval_policy="never"',
        "-c",
        'personality="none"',
    ]
    for feature in DISABLED:
        command.extend(["--disable", feature])
    return command + [
        "--output-schema",
        str(attempt / "schema.json"),
        "--json",
        "--output-last-message",
        str(attempt / "message.json"),
        "-",
    ]


def execute_item(
    root: Path,
    manifest: dict,
    item_id: str,
    binary: str,
    settings: dict,
    retry_failed: bool,
) -> str:
    destination = root / "responses" / f"{item_id}.json"
    if destination.exists():
        accepted_response(root, item_id, manifest)
        return "existing_valid"
    parent = root / "attempts" / item_id
    parent.mkdir(mode=0o700, exist_ok=True)
    prior = list(parent.glob("attempt-*"))
    if prior and not retry_failed:
        return "prior_attempt_requires_explicit_retry"
    attempt = parent / f"attempt-{len(prior) + 1:03d}"
    attempt.mkdir(mode=0o700)
    prompt = (root / "requests" / f"{item_id}.json").read_bytes()
    instructions = (root / "instructions.md").read_bytes()
    if (
        digest(prompt) != manifest["files"][f"requests/{item_id}.json"]
        or digest(instructions) != manifest["files"]["instructions.md"]
    ):
        raise ValueError("Input changed immediately before execution")
    for filename, data in (("prompt.json", prompt), ("instructions.md", instructions)):
        write_new(attempt / filename, data)
    write_json(attempt / "schema.json", response_schema())
    command = codex_command(binary, attempt, settings)
    record = {
        "item_id": item_id,
        "started_utc": utc_now(),
        "command": command,
        "request_sha256": digest(prompt),
        "settings_sha256": digest(json_bytes(settings)),
        "requested_model": settings["model"],
        "served_model_independently_attested": False,
    }
    write_json(attempt / "start.json", record)
    started = time.monotonic()
    env = dict(os.environ)
    for key in ("CODEX_THREAD_ID", "CODEX_SESSION_ID"):
        env.pop(key, None)
    try:
        with (
            (attempt / "prompt.json").open("rb") as stdin,
            (attempt / "events.jsonl").open("xb") as stdout,
            (attempt / "stderr.txt").open("xb") as stderr,
        ):
            process = subprocess.Popen(
                command,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                env=env,
                start_new_session=True,
            )
            try:
                record["returncode"] = process.wait(timeout=settings["timeout_seconds"])
            except BaseException:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                raise
        if record["returncode"]:
            raise ValueError("Codex exited unsuccessfully; see retained stderr")
        events = [
            json.loads(line)
            for line in (attempt / "events.jsonl").read_text().splitlines()
            if line.strip()
        ]
        if any(not isinstance(e, dict) for e in events):
            raise ValueError("Malformed execution event")
        if not any(e.get("type") == "turn.completed" for e in events):
            raise ValueError("No completed model turn")
        if any(
            e.get("type") in ("error", "turn.failed")
            or (
                "item" in e
                and (
                    not isinstance(e["item"], dict)
                    or e["item"].get("type") not in ("reasoning", "agent_message")
                )
            )
            for e in events
        ):
            raise ValueError("Unexpected tool activity or model error")
        response = load_json(attempt / "message.json")
        validate_response(response, item_id)
        record["usage"] = next(
            (
                e.get("usage")
                for e in reversed(events)
                if e.get("type") == "turn.completed"
            ),
            None,
        )
        record["response_sha256"] = digest(json_bytes(response))
        record["status"] = "valid"
        write_json(destination, {"annotation": response, "receipt": record})
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        record.update(status="failed", error=str(exc))
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - started, 3)
        write_json(attempt / "receipt.json", record)
    return record["status"]


def run(root: Path, args) -> dict:
    manifest = checked_manifest(root)
    selected = args.item_id or manifest["item_ids"]
    if len(set(selected)) != len(selected) or set(selected) - set(manifest["item_ids"]):
        raise ValueError("Unknown or duplicate --item-id")
    if args.workers < 1 or args.timeout_seconds <= 0:
        raise ValueError("Workers and timeout must be positive")
    binary = shutil.which(args.codex)
    if not binary:
        raise ValueError("Codex CLI missing; see RUNBOOK.md")
    version = subprocess.check_output(
        [binary, "--version"], text=True, timeout=20
    ).strip()
    help_text = subprocess.check_output(
        [binary, "exec", "--help"], text=True, timeout=20
    )
    for flag in (
        "--ignore-user-config",
        "--ignore-rules",
        "--ephemeral",
        "--output-schema",
    ):
        if flag not in help_text:
            raise ValueError(f"Codex CLI lacks required {flag}")
    subprocess.run([binary, "login", "status"], check=True, timeout=20)
    settings = {
        "model": args.model,
        "effort": args.effort,
        "timeout_seconds": args.timeout_seconds,
        "codex_version": version,
        "codex_entrypoint_sha256": digest(Path(binary).resolve().read_bytes()),
        "input_token_threshold": 200000,
        "mode": "fixed_human_span",
    }
    # These are short legacy excerpts, not whole-trajectory windows. UTF-8 bytes
    # conservatively bound a byte-tokenized text payload; do not claim exact counts.
    for item_id in selected:
        payload_bytes = len((root / "instructions.md").read_bytes()) + len(
            (root / "requests" / f"{item_id}.json").read_bytes()
        )
        if payload_bytes + 8192 > settings["input_token_threshold"]:
            raise ValueError(
                "Oversized fixed-span request; no truncation or resegmentation allowed"
            )
    with run_lock(root):
        settings_path = root / "execution.json"
        if settings_path.exists():
            if load_json(settings_path) != settings:
                raise ValueError("Execution settings changed; prepare a separate run")
        else:
            write_json(settings_path, settings)

        def execute(item_id):
            result = execute_item(
                root, manifest, item_id, binary, settings, args.retry_failed
            )
            print(json.dumps({"item_id": item_id, "status": result}), flush=True)
            return result

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(execute, selected))
    return status(root)


def main() -> int:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--db", type=Path, required=True)
    prep.add_argument("--run", type=Path, required=True)
    prep.add_argument("--expected-items", type=int, default=120)
    status_parser = commands.add_parser("status")
    status_parser.add_argument("--run", type=Path, required=True)
    runner = commands.add_parser("run")
    runner.add_argument("--run", type=Path, required=True)
    runner.add_argument("--model", default="gpt-5.6-sol")
    runner.add_argument("--effort", choices=("low", "medium", "high"), default="high")
    runner.add_argument("--workers", type=int, default=4)
    runner.add_argument("--timeout-seconds", type=int, default=600)
    runner.add_argument("--codex", default="codex")
    runner.add_argument("--item-id", action="append")
    runner.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    root = args.run.resolve()
    try:
        if args.command == "prepare":
            value = prepare(args.db, root, args.expected_items)
            print(json.dumps(value["counts"], indent=2))
            return 0
        value = run(root, args) if args.command == "run" else status(root)
        print(json.dumps(value, indent=2))
        return 0 if value["complete"] else 2
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
