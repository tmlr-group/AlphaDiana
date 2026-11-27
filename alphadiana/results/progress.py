"""Host-side progress snapshots and a plain-text evaluation dashboard."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from alphadiana.results.lifecycle import append_lifecycle_event


class ALEFeedbackProgress:
    """Host-only, per-attempt status for an in-flight ALE feedback workflow."""

    def __init__(self, path: Path, lifecycle_path: Path, **identity: Any) -> None:
        self._path = path
        self._lifecycle_path = lifecycle_path
        self._state = identity

    def update(self, phase: str, **fields: Any) -> None:
        now = datetime.now(timezone.utc).isoformat()
        if (phase, fields.get("current_round", self._state.get("current_round"))) != (
            self._state.get("phase"), self._state.get("current_round")
        ):
            self._state["phase_started_at"] = now
        self._state.update(fields, phase=phase, updated_at=now)
        temporary = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent, delete=False
            ) as handle:
                temporary = Path(handle.name)
                json.dump(self._state, handle, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._path)
            temporary = None
            directory_fd = os.open(self._path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            logging.getLogger(__name__).warning(
                "Could not persist ALE progress at %s", self._path, exc_info=True
            )
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    logging.getLogger(__name__).warning(
                        "Could not remove ALE progress temporary file %s", temporary
                    )
        append_lifecycle_event(
            self._lifecycle_path,
            run_id=self._state["run_id"],
            task_id=self._state["task_id"],
            sample_index=self._state["sample_index"],
            stage="ale_feedback_progress",
            metadata=self._state,
        )


class PlainTextDashboard:
    """Writes a plain-text status file showing per-task O/X marks.

    Format::

        Last updated: 2026-03-12 14:30:00
        Problem t1: OOX (0 left)
        Problem t2: O-- (2 left)
    """

    def __init__(self, path: str | Path, tasks: list[Any], samples_per_task: int = 1) -> None:
        self._path = Path(path).expanduser().resolve()
        self._samples = samples_per_task
        # Deduplicate task_ids while preserving order.
        seen: set[str] = set()
        unique_ids: list[str] = []
        for t in tasks:
            tid = getattr(t, "task_id", str(t))
            if tid not in seen:
                seen.add(tid)
                unique_ids.append(tid)
        self._task_ids: list[str] = unique_ids
        self._results: dict[str, list[bool]] = {tid: [] for tid in self._task_ids}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._write()

    def update(self, task_id: str, correct: bool) -> None:
        """Record a sample result for *task_id* and rewrite the file."""
        if task_id not in self._results:
            self._results[task_id] = []
        self._results[task_id].append(correct)
        self._write()

    def _write(self) -> None:
        lines: list[str] = []
        lines.append(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        for tid in self._task_ids:
            marks = self._results.get(tid, [])
            mark_str = "".join("O" if c else "X" for c in marks)
            remaining = max(0, self._samples - len(marks))
            mark_str += "-" * remaining
            lines.append(f"Problem {tid}: {mark_str} ({remaining} left)")
        self._path.write_text("\n".join(lines) + "\n", encoding="utf-8")
