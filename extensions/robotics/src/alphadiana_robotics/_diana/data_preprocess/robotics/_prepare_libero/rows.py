"""Canonical task-row construction for official LIBERO."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from alphadiana.data_preprocess.core import (
    NormalizeContext,
    PreparedExample,
    raw_digest,
    task_uid,
)

LIBERO_SOURCE_URI = "https://github.com/Lifelong-Robot-Learning/LIBERO"
LIBERO_SUITES = (
    "libero_spatial",
    "libero_object",
    "libero_goal",
    "libero_90",
    "libero_10",
)
DEFAULT_SPLIT = {
    "libero_spatial": "test",
    "libero_object": "test",
    "libero_goal": "test",
    "libero_90": "train",
    "libero_10": "test",
}
EXPECTED_TASK_COUNT = {suite: 90 if suite == "libero_90" else 10 for suite in LIBERO_SUITES}
MINIMUM_INITIAL_STATE_COUNT = 50


def nonempty_string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"LIBERO {field} must be a non-empty string")
    return value.strip()


def nonnegative_integer(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"LIBERO {field} must be a non-negative integer")
    if isinstance(value, int):
        converted = value
    elif isinstance(value, str) and value.strip().isdigit():
        converted = int(value.strip())
    else:
        raise ValueError(f"LIBERO {field} must be a non-negative integer")
    if converted < 0:
        raise ValueError(f"LIBERO {field} must be a non-negative integer")
    return converted


def suite_name(value: Any) -> str:
    suite = nonempty_string(value, field="suite")
    if suite not in LIBERO_SUITES:
        raise ValueError(
            f"unsupported LIBERO suite {suite!r}; expected one of {list(LIBERO_SUITES)}"
        )
    return suite


def _benchmark_factory(benchmarks: Mapping[str, Any], suite: str) -> Any:
    for name, factory in benchmarks.items():
        if str(name).lower() == suite.lower():
            return factory
    raise ValueError(f"LIBERO suite {suite!r} is not registered in this checkout")


def _official_task_string(task: Any, attribute: str) -> str:
    value = getattr(task, attribute, None)
    return nonempty_string(value, field=f"official task {attribute}")


def canonical_rows(
    get_benchmark_dict: Any,
    *,
    suite: str,
    task_order_index: int,
) -> list[dict[str, Any]]:
    """Generate one input row per official LIBERO task."""

    benchmarks = get_benchmark_dict()
    if not isinstance(benchmarks, Mapping):
        raise RuntimeError("LIBERO get_benchmark_dict() must return a mapping")
    factory = _benchmark_factory(benchmarks, suite)
    if not callable(factory):
        raise RuntimeError(f"LIBERO suite factory for {suite!r} is not callable")
    try:
        benchmark = factory(task_order_index)
    except Exception as exc:
        raise ValueError(
            f"LIBERO task_order_index {task_order_index} is not available in suite {suite!r}: {exc}"
        ) from exc
    get_num_tasks = getattr(benchmark, "get_num_tasks", None)
    get_task = getattr(benchmark, "get_task", None)
    get_init_states = getattr(benchmark, "get_task_init_states", None)
    if not all(callable(item) for item in (get_num_tasks, get_task, get_init_states)):
        raise RuntimeError(
            f"LIBERO suite {suite!r} does not expose the required benchmark metadata API"
        )
    try:
        task_count = int(get_num_tasks())
    except Exception as exc:
        raise ValueError(f"LIBERO suite {suite!r} did not report a task count: {exc}") from exc
    expected_task_count = EXPECTED_TASK_COUNT[suite]
    if task_count != expected_task_count:
        raise ValueError(
            f"LIBERO suite {suite!r} must expose exactly {expected_task_count} tasks, "
            f"found {task_count}"
        )

    rows: list[dict[str, Any]] = []
    for task_index in range(task_count):
        try:
            task = get_task(task_index)
        except Exception as exc:
            raise ValueError(
                f"LIBERO task_index {task_index} is not available in suite {suite!r} "
                f"under task_order_index {task_order_index}: {exc}"
            ) from exc
        task_fields: dict[str, str] = {
            "task_name": _official_task_string(task, "name"),
            "language": _official_task_string(task, "language"),
            "problem_folder": _official_task_string(task, "problem_folder"),
            "bddl_file": _official_task_string(task, "bddl_file"),
            "init_states_file": _official_task_string(task, "init_states_file"),
        }
        problem = getattr(task, "problem", None)
        if problem is not None:
            task_fields["problem"] = nonempty_string(problem, field="official task problem")
        try:
            initial_states = get_init_states(task_index)
            initial_state_count = len(initial_states)
        except Exception as exc:
            raise ValueError(
                f"LIBERO initial states are unavailable for suite {suite!r}, "
                f"task_index {task_index}: {exc}"
            ) from exc
        if initial_state_count < MINIMUM_INITIAL_STATE_COUNT:
            raise ValueError(
                f"LIBERO task_index {task_index} in suite {suite!r} has "
                f"{initial_state_count} initial states; at least "
                f"{MINIMUM_INITIAL_STATE_COUNT} are required"
            )

        row: dict[str, Any] = {
            # The prepared dataset identifies the immutable task. Episode
            # ordinals select initial states at evaluation time.
            "source_record_id": _compose_identity(
                [suite, str(task_order_index), str(task_index), task_fields["task_name"]]
            ),
            "suite": suite,
            "task_order_index": task_order_index,
            "task_index": task_index,
            "task_name": task_fields["task_name"],
            "language": task_fields["language"],
            "problem_folder": task_fields["problem_folder"],
            "bddl_file": task_fields["bddl_file"],
            "init_states_file": task_fields["init_states_file"],
            "initial_state_count": initial_state_count,
        }
        if "problem" in task_fields:
            row["problem"] = task_fields["problem"]
        rows.append(row)
    return rows


def _compose_identity(parts: Sequence[str]) -> str:
    """Join identity components without allowing delimiter collisions."""

    return ":".join(quote(part, safe="") for part in parts)


def canonical_normalizer(
    *,
    suite: str,
    environment_version: str,
    source_revision: str,
    dataset_license: str,
    original_content_owner: str,
    original_content_license: str,
):
    """Map rows generated by ``canonical_rows`` into the shared row contract."""

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        row_suite = suite_name(raw.get("suite"))
        if row_suite != suite:
            raise ValueError(f"canonical LIBERO row suite {row_suite!r} does not match {suite!r}")
        record_id = nonempty_string(raw.get("source_record_id"), field="source_record_id")
        instruction = nonempty_string(raw.get("language"), field="task instruction")
        task_name = nonempty_string(raw.get("task_name"), field="task name")
        problem_folder = nonempty_string(raw.get("problem_folder"), field="problem folder")
        bddl_file = nonempty_string(raw.get("bddl_file"), field="BDDL file")
        init_states_file = nonempty_string(raw.get("init_states_file"), field="initial-states file")
        task_order_index = nonnegative_integer(
            raw.get("task_order_index"), field="task_order_index"
        )
        task_index = nonnegative_integer(raw.get("task_index"), field="task_index")
        initial_state_count = nonnegative_integer(
            raw.get("initial_state_count"), field="initial_state_count"
        )
        if initial_state_count < MINIMUM_INITIAL_STATE_COUNT:
            raise ValueError(
                f"LIBERO initial_state_count must be at least {MINIMUM_INITIAL_STATE_COUNT}"
            )
        backend_metadata: dict[str, Any] = {
            "suite": row_suite,
            "task_order_index": task_order_index,
            "task_index": task_index,
            "task_name": task_name,
            "problem_folder": problem_folder,
            "bddl_file": bddl_file,
            "init_states_file": init_states_file,
            "initial_state_count": initial_state_count,
            "protocol": "openpi",
            "action_format": "libero_7d",
        }

        source_metadata: dict[str, Any] = {}
        if "problem" in raw:
            source_metadata["problem"] = nonempty_string(
                raw["problem"], field="official task problem"
            )

        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            group_id=row_suite,
            statement=instruction,
            domain="robotics",
            answer="environment",
            answer_type="none",
            env_payload={
                "benchmark": "libero",
                "environment_version": environment_version,
                "source_revision": source_revision,
                **backend_metadata,
            },
            extra={
                "source_instruction_key": "language",
                "source_id_key": "source_record_id",
                "source_suite_key": "suite",
                "source_demo_id_key": None,
                "source_fields": sorted(raw),
                "source_metadata": source_metadata,
            },
            grader_id="environment_success",
            source_uri=LIBERO_SOURCE_URI,
            source_revision=source_revision,
            dataset_license=dataset_license,
            original_content_owner=original_content_owner,
            original_content_license=original_content_license,
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return normalize
