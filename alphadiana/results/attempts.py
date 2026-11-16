"""Required subject-attempt admission; terminal authority stays in result JSONL.

These immutable records are not best-effort lifecycle telemetry, a score, or
proof that external resources stopped. The owning Runner holds the run lease.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from alphadiana.results.paths import checked_result_path, relative_result_path
from alphadiana.results.reader import load_jsonl_records

ATTEMPT_SCHEMA = "alphadiana.attempt-admission.v1"


@dataclass(frozen=True)
class AttemptIdentity:
    attempt_id: str
    task_id: str
    sample_index: int


class AttemptAdmissionError(RuntimeError):
    """Required admission failed; the subject must not be dispatched or retried."""


class UncertainAttemptError(AttemptAdmissionError):
    """Retained admission has no attributable terminal row; replay is refused."""

    def __init__(
        self,
        attempts: tuple[AttemptIdentity, ...],
        *,
        reason="no committed terminal row",
    ):
        self.attempts = attempts
        self.attempt_ids = tuple(item.attempt_id for item in attempts)
        super().__init__(
            f"Uncertain subject attempts {self.attempt_ids}: {reason}. "
            "Preserve this run for reconciliation; automatic replay is unsupported."
        )


class TrackedRedoError(AttemptAdmissionError):
    """An in-place redo cannot distinguish generations in existing result readers."""


class AttemptAuthority:
    def __init__(self, output_dir: Path, run_id: str):
        self.run_id = run_id
        self._output_dir = output_dir.resolve()
        relative = relative_result_path(run_id, label="Run ID")
        self.directory = self._output_dir / relative / "attempt_admissions"
        self.results = self._output_dir / f"{run_id}.jsonl"
        self._pending: dict[tuple[str, int], AttemptIdentity] = {}
        self._lock = threading.Lock()

    def _checked_path(self, path: Path) -> Path:
        return checked_result_path(self._output_dir, path.relative_to(self._output_dir))

    def check_recovery(self, *, redo_all=False) -> None:
        """Refuse unresolved tracked history before setup or destructive writes.

        No ledger means historical admission coverage is unknown. Legacy result
        reading/completion rules remain usable; no prior non-start is inferred.
        """
        attempts = []
        try:
            directory = self._checked_path(self.directory)
            if not directory.exists():
                return
            for path in sorted(directory.iterdir()):
                path = checked_result_path(directory, Path(path.name))
                record = json.loads(path.read_text(encoding="utf-8"))
                valid = (
                    isinstance(record, dict)
                    and set(record)
                    == {
                        "schema",
                        "run_id",
                        "attempt_id",
                        "task_id",
                        "sample_index",
                        "created_at",
                    }
                    and record["schema"] == ATTEMPT_SCHEMA
                    and record["run_id"] == self.run_id
                    and isinstance(record["attempt_id"], str)
                    and re.fullmatch(r"[0-9a-f]{32}", record["attempt_id"])
                    and path.name == record["attempt_id"] + ".json"
                    and isinstance(record["task_id"], str)
                    and bool(record["task_id"])
                    and type(record["sample_index"]) is int
                    and record["sample_index"] >= 0
                    and isinstance(record["created_at"], str)
                    and bool(record["created_at"])
                )
                if not valid:
                    raise ValueError(f"Invalid admission record: {path.name}")
                attempts.append(
                    AttemptIdentity(
                        record["attempt_id"], record["task_id"], record["sample_index"]
                    )
                )
            results = self._checked_path(self.results)
            rows = load_jsonl_records(results)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            affected = tuple(attempts) or (AttemptIdentity("unknown", "unknown", 0),)
            raise UncertainAttemptError(
                affected, reason="attempt history is unreadable or invalid"
            ) from exc
        by_id = {}
        for row in rows:
            if isinstance(row.get("attempt_id"), str):
                by_id.setdefault(row["attempt_id"], []).append(row)
        unresolved = []
        for attempt in attempts:
            matching = by_id.get(attempt.attempt_id, [])
            if len(matching) != 1 or not self._terminal_row(matching[0], attempt):
                unresolved.append(attempt)
        if unresolved:
            raise UncertainAttemptError(tuple(unresolved))
        if redo_all and attempts:
            raise TrackedRedoError(
                "In-place redo is unsupported for tracked attempt history; select a distinct new run_id"
            )

    def _terminal_row(self, row, attempt):
        return (
            row.get("run_id") == self.run_id
            and row.get("task_id") == attempt.task_id
            and type(row.get("sample_index")) is int
            and row["sample_index"] == attempt.sample_index
            and isinstance(row.get("score_status"), str)
            and bool(row["score_status"])
            and isinstance(row.get("timestamp"), str)
            and bool(row["timestamp"])
            and {"predicted", "score", "correct"} <= set(row)
        )

    def admit(self, task_id: str, sample_index: int) -> AttemptIdentity:
        key = (task_id, sample_index)
        with self._lock:
            if key in self._pending:
                raise UncertainAttemptError((self._pending[key],))
            attempt = AttemptIdentity(uuid4().hex, task_id, sample_index)
            self._pending[key] = attempt
            record = {
                "schema": ATTEMPT_SCHEMA,
                "run_id": self.run_id,
                **asdict(attempt),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                destination = self._checked_path(self.directory / (attempt.attempt_id + ".json"))
                destination.parent.mkdir(parents=True, exist_ok=True)
                # A partial record after interruption is retained and refuses
                # recovery. Never rename over or silently remove an admission.
                with destination.open("x", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, sort_keys=True) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except (OSError, ValueError) as exc:
                raise AttemptAdmissionError(
                    f"Cannot persist attempt {attempt.attempt_id}; subject not dispatched"
                ) from exc
            return attempt

    def recorded(self, attempt: AttemptIdentity) -> None:
        """Forget only live pending state after ResultStore confirms its own write."""
        with self._lock:
            if self._pending.get((attempt.task_id, attempt.sample_index)) == attempt:
                self._pending.pop((attempt.task_id, attempt.sample_index))
