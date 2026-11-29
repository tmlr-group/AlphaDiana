"""Harness-independent clocks; solve timing ends before independent scoring."""

from __future__ import annotations

import logging
import time
from uuid import uuid4

logger = logging.getLogger(__name__)


class AttemptObservation:
    def __init__(self, window_id: str, execution_id: str, *, enabled: bool = True):
        self.enabled = enabled
        self.window_id = window_id
        self.execution_id = execution_id
        self.started_at = time.time()
        self.started = time.monotonic()
        self.finished = None

    def finish(self, response) -> None:
        """Attach a separate clock without relabeling harness wall_time_sec."""
        if not self.enabled:
            return
        try:
            if self.finished is None:
                self.finished = {
                    "schema_version": 1,
                    "window_id": self.window_id,
                    "execution_id": self.execution_id,
                    "started_at": self.started_at,
                    "ended_at": time.time(),
                    "duration_sec": time.monotonic() - self.started,
                    "boundary": "worker_admission_through_solve_including_sandbox_acquisition",
                }
            response.metadata = dict(response.metadata or {})
            response.metadata["workflow_observation"] = dict(self.finished)
        except Exception:
            logger.exception("Could not attach workflow observation")


def window_id() -> str:
    return uuid4().hex
