"""Benchmark base class and BenchmarkTask dataclass."""

from __future__ import annotations

import logging
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

NON_RETRYABLE_DATASET_ERRORS = (PermissionError, FileNotFoundError, ValueError, OSError)
READ_ONLY_CACHE_RE = re.compile(r"read.?only|permission denied|erofs", re.IGNORECASE)


def load_dataset(*args: Any, **kwargs: Any) -> Any:
    """Thin wrapper kept patchable by tests and loader modules."""
    # Native/custom tasks do not need the optional datasets/Arrow runtime.
    import datasets

    return datasets.load_dataset(*args, **kwargs)


@dataclass
class BenchmarkTask:
    """A single task/problem from a benchmark."""

    task_id: str
    problem: str
    ground_truth: Any
    metadata: dict = field(default_factory=dict)
    attachments: dict[str, bytes] = field(default_factory=dict)


def public_text_task(task: BenchmarkTask) -> BenchmarkTask:
    """Expose a text/image task without evaluator bindings or private metadata."""
    return BenchmarkTask(
        task_id=task.task_id,
        problem=task.problem,
        ground_truth=None,
        metadata={
            key: task.metadata[key]
            for key in ("sample_index", "execution_id")
            if key in task.metadata
        },
        attachments=dict(task.attachments),
    )


def load_dataset_with_retry(
    dataset_path: str,
    config_name: str | None = None,
    *,
    split: str = "train",
    max_retries: int = 3,
    base_delay: float = 2.0,
    max_delay: float = 60.0,
    **kwargs: Any,
) -> Any:
    """Load a HuggingFace dataset with retry and exponential backoff.

    Handles transient network errors and HF hub rate limits gracefully.
    """
    for attempt in range(max_retries + 1):
        try:
            return load_dataset(dataset_path, config_name, split=split, **kwargs)
        except (ConnectionError, TimeoutError) as exc:
            if attempt < max_retries:
                delay = min(base_delay * (2 ** attempt), max_delay)
                jitter = random.uniform(0, delay * 0.3)
                logger.warning(
                    "Dataset load attempt %d/%d failed for %s: %s. Retrying in %.1fs",
                    attempt + 1, max_retries + 1, dataset_path, exc, delay + jitter,
                )
                time.sleep(delay + jitter)
            else:
                raise
        except OSError as exc:
            if READ_ONLY_CACHE_RE.search(str(exc)):
                raise RuntimeError(
                    "HF cache appears read-only. Set HF_DATASETS_CACHE to a writable "
                    f"directory. Underlying error: {exc}"
                ) from exc
            raise
        except NON_RETRYABLE_DATASET_ERRORS:
            raise
        except Exception as exc:
            if attempt < max_retries:
                delay = min(base_delay * (2 ** attempt), max_delay)
                jitter = random.uniform(0, delay * 0.3)
                logger.warning(
                    "Dataset load attempt %d/%d failed for %s: %s. Retrying in %.1fs",
                    attempt + 1, max_retries + 1, dataset_path, exc, delay + jitter,
                )
                time.sleep(delay + jitter)
            else:
                raise


class Benchmark(ABC):
    """Abstract base class for benchmarks."""

    name: str = ""
    requires_serial_execution: bool = False

    @classmethod
    def validate_experiment_config(cls, config) -> list[str]:
        """Validate task-owned execution constraints before starting an agent."""
        if cls.requires_serial_execution and config.max_concurrent != 1:
            return [f"benchmark '{cls.name}' requires max_concurrent=1"]
        return []

    @abstractmethod
    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        """Fetch/parse the dataset and return a list of tasks."""
        ...

    def default_scorer(self) -> str:
        """Suggest a default scorer name (can be overridden by config)."""
        return "exact_match"

    def campaign_task_identity(self, tasks: list[BenchmarkTask]) -> object:
        """Identify consumed inputs stored outside serialized task objects.

        File-backed benchmark adapters contribute their verifier/runtime inputs
        before campaign checkpoint reuse. Inline task content is bound by Runner.
        """
        return None

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        """Project agent inputs when a benchmark keeps private scorer bindings.

        Existing benchmarks retain their current contract. Benchmarks with
        evaluator-private metadata override this method; the scorer and stored
        evidence continue to receive the original task, not this projection.
        """
        return task
