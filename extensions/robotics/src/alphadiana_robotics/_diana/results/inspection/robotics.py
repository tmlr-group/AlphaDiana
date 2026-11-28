"""Attempt splitting and robotics outcome/process-metric summaries."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

ROBOTICS_OUTCOMES = ("valid", "infra_invalid", "protocol_error", "official_exclusion")


def robotics_attempts(records) -> dict:
    """Split primary records from labelled replacements without double counting.

    Records may come from several runs. Each task sample has at most one
    primary record; a replacement must name the run it replaces and a primary
    record of the same task sample. Primary numbers use primary records only.
    """
    primary, replacements = {}, []
    for record in records:
        metadata = record.get("metadata") or {}
        attempt = metadata.get("robotics_attempt") or {"role": "primary"}
        key = (record["task_id"], record.get("sample_index", 0))
        if attempt.get("role") == "replacement":
            if not attempt.get("replaces_run_id"):
                raise ValueError("A replacement record must name the run it replaces")
            replacements.append(record)
        elif key in primary:
            raise ValueError(f"Two primary records for task sample {key}")
        else:
            primary[key] = record
    for record in replacements:
        key = (record["task_id"], record.get("sample_index", 0))
        if key not in primary:
            raise ValueError(f"Replacement for {key} has no primary record")
        source = primary[key].get("run_id")
        if not source:
            raise ValueError(
                f"Supply the source run_id on the legacy primary record for {key}"
            )
        if record["metadata"]["robotics_attempt"]["replaces_run_id"] != source:
            raise ValueError(f"Replacement for {key} names a different primary run")
    return {"primary": list(primary.values()), "replacements": replacements}


def _outcome(record) -> str:
    outcome = (record.get("metadata") or {}).get("robotics_outcome")
    if outcome == "valid" and type(record.get("correct")) is not bool:
        return "unscored"  # a VALID episode whose scoring failed
    return outcome if outcome in ROBOTICS_OUTCOMES else "unlabelled"


def _process_means(records) -> dict:
    """Average each metric over episodes that recorded it."""
    blocks = [
        block
        for record in records
        if isinstance(
            block := (record.get("score_metadata") or {}).get("process_metrics"), dict
        )
        and "error" not in block
    ]
    values = defaultdict(list)
    count_maps = {
        "tool_calls_by_tool": Counter(),
        "tool_calls_by_disposition": Counter(),
    }
    count_map_episodes = Counter()
    stop_reasons = Counter()
    for block in blocks:
        for name, value in block.items():
            if name in count_maps and isinstance(value, dict):
                count_map_episodes[name] += 1
                count_maps[name].update(
                    {
                        key: count
                        for key, count in value.items()
                        if type(count) is int and count >= 0
                    }
                )
            elif type(value) is int or (type(value) is float and math.isfinite(value)):
                values[name].append(value)
        reason = block.get("stop_reason")
        if isinstance(reason, str):
            stop_reasons[reason] += 1
    means = {name: sum(items) / len(items) for name, items in values.items()}
    for name, counts in count_maps.items():
        # Missing keys within a recorded map represent zero calls.
        for key, total in counts.items():
            means[f"{name}.{key}"] = total / count_map_episodes[name]
    return {
        "episodes": len(blocks),
        "means": dict(sorted(means.items())),
        "stop_reasons": dict(stop_reasons),
    }


def _tally(records) -> dict:
    counts = {name: 0 for name in (*ROBOTICS_OUTCOMES, "unscored", "unlabelled")}
    valid = []
    for record in records:
        outcome = _outcome(record)
        counts[outcome] += 1
        if outcome == "valid":
            valid.append(record)
    successes = sum(record.get("correct") is True for record in valid)
    graded = [
        record["score"]
        for record in valid
        if (record.get("score_metadata") or {}).get("score_source") == "native_graded"
    ]
    return {
        "episodes": len(records),
        "successes": successes,
        "success_rate": successes / counts["valid"] if counts["valid"] else None,
        # Official tiered score (0-1) over valid episodes that recorded one;
        # the rest are excluded from the mean and counted apart.
        "mean_graded_score": sum(graded) / len(graded) if graded else None,
        "graded_scored": len(graded),
        "graded_missing": len(valid) - len(graded),
        "process_metrics": _process_means(valid),
        **counts,
    }


def _task_name(record) -> str:
    robotics = (record.get("task_metadata") or {}).get("robotics") or {}
    name = (robotics.get("case") or {}).get("task") or robotics.get("task_name")
    return name if isinstance(name, str) else record["task_id"]


def robotics_summary(records) -> dict:
    """Success over valid primary episodes; every other outcome counted apart.

    Diana's planned-sample views (avg@k, pass@k, expected-sample accuracy)
    count an unscored episode as a failure; robotics reports use this summary,
    where infra-invalid, protocol-error and excluded episodes leave the
    denominator and replacements are reported beside, never inside, it.
    ``per_task`` repeats the primary tally for each native task.
    """
    split = robotics_attempts(records)
    tasks = {}
    for record in split["primary"]:
        tasks.setdefault(_task_name(record), []).append(record)
    return {
        "primary": _tally(split["primary"]),
        "replacements": _tally(split["replacements"]),
        "per_task": {name: _tally(group) for name, group in sorted(tasks.items())},
    }
