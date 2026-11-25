"""BatchRunner — run multiple experiment configs sequentially or in parallel."""

from __future__ import annotations

import logging
import threading
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TYPE_CHECKING
from pathlib import Path

from alphadiana.workflows.runner import Runner

if TYPE_CHECKING:
    from alphadiana.workflows.config.experiment_config import ExperimentConfig

logger = logging.getLogger(__name__)


class BatchRunner:
    """Run a list of experiment configs, either sequentially or in parallel."""

    def __init__(
        self,
        configs: list[ExperimentConfig],
        parallel: bool = False,
        max_workers: int | None = None,
        max_concurrent_attempts: int | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self._configs = configs
        self._parallel = parallel
        self._max_workers = max_workers or len(configs)
        if max_concurrent_attempts is not None and (
            type(max_concurrent_attempts) is not int or max_concurrent_attempts < 1
        ):
            raise ValueError("max_concurrent_attempts must be a positive integer")
        if max_concurrent_attempts is not None:
            self._max_workers = min(self._max_workers, max_concurrent_attempts)
        active_runners = max(1, min(self._max_workers, len(configs))) if parallel else 1
        # Partition eager pool capacity; its aggregate cannot exceed the
        # campaign budget. The shared semaphore also gates physical attempts.
        self._attempt_capacity = (
            max(1, max_concurrent_attempts // active_runners)
            if max_concurrent_attempts is not None
            else None
        )
        self._attempt_limiter = (
            threading.BoundedSemaphore(max_concurrent_attempts)
            if max_concurrent_attempts is not None
            else None
        )
        self._cancel = cancel_event or (
            threading.Event() if max_concurrent_attempts is not None else None
        )

    def run(self) -> list:
        if not self._configs:
            return []
        if self._cancel is not None and self._cancel.is_set():
            return [None] * len(self._configs)
        destinations = [
            (Path(config.output_dir).expanduser().resolve(), config.run_id)
            for config in self._configs
        ]
        if len(set(destinations)) != len(destinations):
            raise ValueError("Duplicate batch output destinations")
        if self._parallel:
            return self._run_parallel()
        return self._run_sequential()

    def _run_sequential(self) -> list:
        summaries = []
        for config in self._configs:
            if self._cancel is not None and self._cancel.is_set():
                summaries.append(None)
                continue
            runner = None
            try:
                runner = self._runner(config)
                runner.setup()
                summary = runner.run()
                summaries.append(summary)
            except Exception as exc:
                logger.error("Run %s failed: %s", config.run_id, exc)
                summaries.append(None)
            finally:
                if runner is not None:
                    runner.teardown()
        return summaries

    def _run_parallel(self) -> list:
        summaries = [None] * len(self._configs)
        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            future_to_idx = {}
            for i, config in enumerate(self._configs):
                future = pool.submit(copy_context().run, self._run_one, config)
                future_to_idx[future] = i
            try:
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    try:
                        summaries[idx] = future.result()
                    except Exception as exc:
                        logger.error(
                            "Run %s failed: %s", self._configs[idx].run_id, exc
                        )
            except BaseException:
                if self._cancel is not None:
                    self._cancel.set()
                for future in future_to_idx:
                    future.cancel()
                raise
        return summaries

    def _runner(self, config):
        options = {}
        if self._cancel is not None:
            options["cancel_event"] = self._cancel
        if self._attempt_limiter is not None:
            options["attempt_limiter"] = self._attempt_limiter
            options["attempt_capacity"] = self._attempt_capacity
        return Runner(config, **options)

    def _run_one(self, config: ExperimentConfig):
        if self._cancel is not None and self._cancel.is_set():
            return None
        runner = self._runner(config)
        try:
            if self._cancel is not None and self._cancel.is_set():
                return None
            runner.setup()
            if self._cancel is not None and self._cancel.is_set():
                return None
            return runner.run()
        finally:
            runner.teardown()
