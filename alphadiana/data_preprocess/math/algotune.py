"""Project an official AlgoTune checkout onto public Math task data."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from alphadiana.data_preprocess.math.task import MathTask

SOURCE_URL = "https://github.com/oripress/AlgoTune"
SOURCE_REVISION = "dff9914c10800c7a031c9e8c3d4d1c8cd1b38906"
BENCHMARK_NAME = "algotune"

_TASK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]*\Z")
_CATEGORY = re.compile(r"(?im)^Category:\s*([a-z0-9_-]+)\s*$")


def load_tasks(upstream_root: Path) -> tuple[MathTask, ...]:
    """Load every task from an official-shaped ``AlgoTuneTasks`` directory.

    The task implementation is deliberately not imported here. AlgoTune's task
    modules bring task-specific numerical dependencies; only the official
    evaluator should import them when a candidate is actually scored.
    """

    root = _path(upstream_root, field="upstream_root")
    tasks_root = root / "AlgoTuneTasks"
    if not tasks_root.is_dir():
        raise ValueError(f"AlgoTune checkout has no task directory: {tasks_root}")

    tasks: list[MathTask] = []
    for task_root in sorted(tasks_root.iterdir(), key=lambda path: path.name):
        if not task_root.is_dir() or task_root.name.startswith((".", "__")):
            continue
        task_id = task_root.name
        if _TASK_NAME.fullmatch(task_id) is None:
            raise ValueError(f"invalid AlgoTune task directory name {task_id!r}")
        description_path = task_root / "description.txt"
        implementation_path = task_root / f"{task_id}.py"
        missing = [
            path.name for path in (description_path, implementation_path) if not path.is_file()
        ]
        if missing:
            raise ValueError(f"AlgoTune task {task_id!r} is missing {', '.join(missing)}")
        try:
            description_bytes = description_path.read_bytes()
            implementation_bytes = implementation_path.read_bytes()
            description = description_bytes.decode("utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"could not read AlgoTune task {task_id!r}: {exc}") from exc
        if not description:
            raise ValueError(f"AlgoTune task {task_id!r} has an empty description")
        category_match = _CATEGORY.search(description)
        if category_match is None:
            raise ValueError(f"AlgoTune task {task_id!r} has no Category field")
        tasks.append(
            MathTask(
                input_id=task_id,
                problem=description,
                metadata={
                    "benchmark": BENCHMARK_NAME,
                    "task_id": task_id,
                    "category": category_match.group(1).lower(),
                    "source_url": SOURCE_URL,
                    "source_revision": SOURCE_REVISION,
                    "source_path": f"AlgoTuneTasks/{task_id}",
                    "description_sha256": hashlib.sha256(description_bytes).hexdigest(),
                    "implementation_sha256": hashlib.sha256(implementation_bytes).hexdigest(),
                    "score_direction": "maximize",
                },
            )
        )
    if not tasks:
        raise ValueError(f"AlgoTune checkout contains no tasks: {tasks_root}")
    return tuple(tasks)


def validate_task_id(value: object) -> str:
    """Return one safe official task identifier."""

    if not isinstance(value, str) or _TASK_NAME.fullmatch(value) is None:
        raise ValueError("AlgoTune task_id must contain letters, digits, or underscores")
    return value


def _path(value: Path, *, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    return value.expanduser().resolve()
