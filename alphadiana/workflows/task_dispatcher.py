"""Task dispatcher for sequential or concurrent task execution."""

from __future__ import annotations

from contextvars import copy_context

import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, Future
from typing import Any, Callable

logger = logging.getLogger(__name__)


class TaskDispatcher:
    """Dispatches benchmark tasks to a solve function, either sequentially
    or concurrently using a thread pool."""

    def __init__(
        self,
        max_concurrent: int = 1,
        cancel_event: threading.Event | None = None,
        task_retries: int = 0,
        retry_if: Callable[[Exception], bool] | None = None,
        stop_on_error: bool = False,
        attempt_limiter: threading.BoundedSemaphore | None = None,
    ) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self._cancel = cancel_event
        self._task_retries = max(0, task_retries)
        self._retry_if = retry_if
        self._stop_on_error = bool(stop_on_error)
        self._attempt_limiter = attempt_limiter

    @property
    def cancelled(self) -> bool:
        return self._cancel is not None and self._cancel.is_set()

    def dispatch(
        self,
        tasks: list,
        solve_fn: Callable[[Any], dict],
    ) -> list[dict]:
        """Dispatch all tasks through *solve_fn* and return a list of outcomes.

        Each outcome dict contains:
          - task_id: str
          - success: bool
          - result: <return value of solve_fn> (if success)
          - error: str (if not success)
        """
        if self.max_concurrent == 1:
            return self._dispatch_sequential(tasks, solve_fn)
        return self._dispatch_concurrent(tasks, solve_fn)

    @staticmethod
    def _item_id(item: Any) -> str:
        """Extract a human-readable ID from a work item (task or (task, sample_index) tuple)."""
        if isinstance(item, tuple) and len(item) == 2:
            task, si = item
            tid = getattr(task, "task_id", "?")
            return f"{tid}[s{si}]" if si > 0 else tid
        return getattr(item, "task_id", str(id(item)))

    def _solve_with_retry(
        self, task: Any, solve_fn: Callable[[Any], dict],
    ) -> dict:
        """Call *solve_fn* with up to *_task_retries* retries on failure."""
        for attempt in range(self._task_retries + 1):
            try:
                if self._attempt_limiter is None:
                    if self.cancelled:
                        raise RuntimeError("Attempt cancelled before dispatch")
                    return solve_fn(task)
                while not self._attempt_limiter.acquire(timeout=0.05):
                    if self.cancelled:
                        raise RuntimeError("Attempt cancelled before campaign admission")
                try:
                    if self.cancelled:
                        raise RuntimeError("Attempt cancelled before campaign admission")
                    return solve_fn(task)
                finally:
                    self._attempt_limiter.release()
            except Exception as exc:
                task_id = self._item_id(task)
                retry_allowed = not self.cancelled and (self._retry_if(exc) if self._retry_if is not None else True)
                if attempt < self._task_retries and retry_allowed:
                    delay = min(2.0 * (2 ** attempt), 60.0)
                    jitter = random.uniform(0, delay * 0.3)
                    logger.warning(
                        "Task %s attempt %d/%d failed: %s. Retrying in %.1fs",
                        task_id, attempt + 1, self._task_retries + 1,
                        exc, delay + jitter,
                    )
                    if self._cancel is not None:
                        if self._cancel.wait(delay + jitter):
                            raise RuntimeError("Attempt cancelled during retry wait") from exc
                    else:
                        time.sleep(delay + jitter)
                else:
                    raise

    def _dispatch_sequential(
        self,
        tasks: list,
        solve_fn: Callable[[Any], dict],
    ) -> list[dict]:
        outcomes: list[dict] = []
        total = len(tasks)
        for idx, task in enumerate(tasks, 1):
            if self.cancelled:
                logger.info("Dispatch cancelled, stopping after %d/%d tasks", idx - 1, total)
                break
            task_id = self._item_id(task)
            logger.info("Processing task %s (%d/%d)", task_id, idx, total)
            try:
                result = self._solve_with_retry(task, solve_fn)
                outcomes.append({
                    "task_id": task_id,
                    "success": True,
                    "result": result,
                })
            except Exception as exc:
                logger.error("Task %s failed: %s", task_id, exc, exc_info=True)
                outcomes.append({
                    "task_id": task_id,
                    "success": False,
                    "error": str(exc),
                })
                if self._stop_on_error:
                    logger.error(
                        "Stopping sequential dispatch after task %s because its "
                        "state may affect later work items",
                        task_id,
                    )
                    break
        return outcomes

    def _dispatch_concurrent(
        self,
        tasks: list,
        solve_fn: Callable[[Any], dict],
    ) -> list[dict]:
        outcomes: list[dict] = []
        total = len(tasks)
        with ThreadPoolExecutor(max_workers=self.max_concurrent) as executor:
            future_to_task: dict[Future, Any] = {}
            for task in tasks:
                if self.cancelled:
                    logger.info("Dispatch cancelled, not submitting remaining tasks")
                    break
                # Each submission needs its own context: one Context cannot be
                # entered concurrently by workers from the same or another job.
                future = executor.submit(copy_context().run, self._solve_with_retry, task, solve_fn)
                future_to_task[future] = task

            completed = 0
            for future in as_completed(future_to_task):
                completed += 1
                task = future_to_task[future]
                task_id = self._item_id(task)
                logger.info("Completed task %s (%d/%d)", task_id, completed, total)
                try:
                    result = future.result()
                    outcomes.append({
                        "task_id": task_id,
                        "success": True,
                        "result": result,
                    })
                except Exception as exc:
                    logger.error("Task %s failed: %s", task_id, exc, exc_info=True)
                    outcomes.append({
                        "task_id": task_id,
                        "success": False,
                        "error": str(exc),
                    })

                # After collecting each result, check cancellation to stop early
                if self.cancelled:
                    # Cancel pending futures (won't interrupt running ones)
                    for f in future_to_task:
                        f.cancel()
                    logger.info("Dispatch cancelled, skipping remaining tasks")
                    break
        return outcomes
