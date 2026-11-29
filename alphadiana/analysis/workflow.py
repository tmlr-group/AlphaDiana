"""Whole-workflow measurements over all saved attempts, with explicit coverage."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from alphadiana.analysis.measurements import (
    Figure,
    Measurement,
    conflicting_zero_usage,
    measured_usage,
)
from alphadiana.results.inspection.provider_capture import read_requests
from alphadiana.results.statistics import RunStatistics, latest_samples
from alphadiana.results.status import VALID_SCORE_STATUS


def _nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and value >= 0 else None



def _observed_resource(row, field):
    if row[field] is not None:
        return row[field]
    return _nonnegative((row.get("usage_provenance") or {}).get("observed_" + field))


def _percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lo, hi = math.floor(position), math.ceil(position)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def _native_input_tokens(provenance):
    """Recover input totals only from complete, identity-verified native usage."""
    if provenance.get("source") in {"exclusive_service_counters", "task_bound_provider_capture"}:
        counts = [provenance.get("input_tokens")]
    elif provenance.get("source") == "openclaw_session":
        totals = provenance.get("native_totals", {})
        counts = [totals.get(key) for key in ("input", "cacheRead", "cacheWrite")]
    elif provenance.get("source") == "opencode_output":
        # OpenCode 1.3.2 Session.getUsage stores input excluding cache reads/writes:
        # https://github.com/anomalyco/opencode/blob/v1.3.2/packages/opencode/src/session/index.ts
        native = provenance.get("native_usage", [])
        if not provenance.get("task_identity_verified") or len(
            native
        ) != provenance.get("completed_steps"):
            return None
        counts = []
        for request in native:
            tokens = request.get("tokens") or {}
            cache = tokens.get("cache") or {}
            counts.extend((tokens.get("input"), cache.get("read"), cache.get("write")))
    else:
        return None
    if not counts or any(type(value) is not int or value < 0 for value in counts):
        return None
    return sum(counts)


def execution_records(records):
    """Rescoring the same identified execution does not create a new attempt."""
    selected = {}
    for index, record in enumerate(records):
        identity = (record.get("metadata") or {}).get("execution_id") or (
            record.get("artifact_manifest") or {}
        ).get("attempt_id")
        key = (
            record["task_id"],
            record.get("sample_index", 0),
            identity or f"legacy-row:{index}",
        )
        selected[key] = record
    return list(selected.values())


def load_executions(source):
    """One history and deduplication policy for metrics and graph selection."""
    try:
        return execution_records(source.execution_history()), True, []
    except (OSError, ValueError) as exc:
        return (execution_records(source.records(latest=False)), False,
                [f"execution_history_unverified: {exc}"])


class WorkflowMetrics:
    name = "workflow"

    def measure(self, artifacts):
        summaries, attempts, samples, windows, outcomes, requests, coverage = [], [], [], [], [], [], {}
        for source in artifacts:
            label = source.path.stem
            history, history_complete, diagnostics = load_executions(source)
            manifest = source.manifest()
            base = RunStatistics.from_records(history, manifest)
            continuous = base.score_contract["kind"] == "continuous"
            by_sample = defaultdict(list)
            current_attempts = []
            for index, record in enumerate(history):
                meta = record.get("metadata") or {}
                clock = meta.get("workflow_observation") or {}
                usage = record.get("token_usage") or {}
                incoming = _nonnegative(
                    usage.get("prompt_tokens", usage.get("input_tokens"))
                )
                if conflicting_zero_usage(record):
                    incoming = None
                outgoing, provenance = None, {"source": "unavailable"}
                try:
                    measured = measured_usage(source, record)
                    outgoing, provenance = measured.output_tokens, source.provenance_paths(measured.provenance)
                    if provenance.get("workflow_usage_incomplete"):
                        incoming = None
                    elif incoming is None or provenance.get("persisted_usage_rejected") or provenance.get("source") == "task_bound_provider_capture":
                        incoming = _native_input_tokens(provenance)
                except Exception as exc:  # noqa: BLE001 -- observation failure stays visible and cannot change scores
                    incoming = None
                    diagnostics.append(f"attempt {index}: {type(exc).__name__}: {exc}")
                cost = _nonnegative(meta.get("cost_usd"))
                row = {
                    "run": label,
                    "execution_index": index,
                    "task_id": record["task_id"],
                    "sample_index": record.get("sample_index", 0),
                    "attempt_id": record.get("attempt_id") or (record.get("artifact_manifest") or {}).get(
                        "attempt_id"
                    ),
                    "execution_id": meta.get("execution_id"),
                    "window_id": clock.get("window_id"),
                    "score_status": record.get("score_status"),
                    "correct": record.get("correct"),
                    "finish_reason": record.get("finish_reason"),
                    "started_at": _nonnegative(clock.get("started_at")),
                    "ended_at": _nonnegative(clock.get("ended_at")),
                    "duration_sec": _nonnegative(clock.get("duration_sec")),
                    "harness_wall_time_sec": _nonnegative(record.get("wall_time_sec")),
                    "input_tokens": incoming,
                    "output_tokens": outgoing,
                    "cost_usd": cost,
                    "usage_provenance": provenance,
                    "cost_provenance": "reported metadata.cost_usd"
                    if cost is not None
                    else "unavailable",
                }
                try:
                    requests.extend({
                        **request, "run": label, "task_id": row["task_id"],
                        "execution_id": row["execution_id"], "attempt_id": row["attempt_id"],
                    } for request in read_requests(source, record))
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    diagnostics.append(f"attempt {index}: provider_requests_unavailable: {exc}")
                current_attempts.append(row)
                by_sample[(row["task_id"], row["sample_index"])].append(row)
            attempts.extend(current_attempts)
            elapsed = []
            for (task_id, sample_index), rows in by_sample.items():
                valid = all(
                    r["started_at"] is not None
                    and r["ended_at"] is not None
                    and r["ended_at"] >= r["started_at"]
                    for r in rows
                )
                duration = (
                    max(r["ended_at"] for r in rows)
                    - min(r["started_at"] for r in rows)
                    if valid
                    else None
                )
                if duration is not None:
                    elapsed.append(duration)
                samples.append(
                    {
                        "run": label,
                        "task_id": task_id,
                        "sample_index": sample_index,
                        "attempts": len(rows),
                        "retries": len(rows) - 1,
                        "elapsed_sec": duration,
                    }
                )
            run_windows = []
            seen_windows = set()
            for window in manifest.get("workflow_windows", []):
                wid = window.get("window_id")
                if not wid or wid in seen_windows:
                    diagnostics.append("duplicate_or_missing_window_identity")
                    continue
                seen_windows.add(wid)
                cohort = {tuple(key) for key in window.get("cohort", [])}
                records = [
                    r
                    for r in history
                    if (r.get("metadata") or {})
                    .get("workflow_observation", {})
                    .get("window_id")
                    == wid
                ]
                final = latest_samples(records)
                observed = {(r["task_id"], r.get("sample_index", 0)) for r in final}
                duration = _nonnegative(window.get("duration_sec"))
                complete = (
                    history_complete
                    and window.get("complete") is True
                    and observed == cohort
                    and bool(cohort)
                )
                correct = None if continuous else sum(
                    r.get("score_status") == VALID_SCORE_STATUS
                    and r.get("correct") is True
                    for r in final
                )
                row = {
                    "run": label,
                    **window,
                    "cohort": [list(key) for key in sorted(cohort)],
                    "observed_samples": len(observed),
                    "correct": correct,
                    "coverage_complete": complete,
                    "correct_per_sec": correct / duration
                    if complete and duration and correct is not None
                    else None,
                }
                windows.append(row)
                run_windows.append(row)
            summary = {
                "run": label,
                "agent": manifest.get("agent_name")
                or next(
                    (r.get("agent_name") for r in history if r.get("agent_name")), None
                ),
                "requested": base.expected_sample_count,
                "observed": len(base.results),
                "score_kind": base.score_contract["kind"],
                "correct": None if continuous else base.correct,
                "accuracy": base.correct / base.expected_sample_count
                if base.expected_sample_count and not continuous
                else None,
                "attempts": len(history),
                "retries": len(history) - len(base.results),
                "sample_latency_p50_sec": _percentile(elapsed, 0.5),
                "sample_latency_p95_sec": _percentile(elapsed, 0.95),
                "attempt_latency_p50_sec": _percentile(
                    [
                        r["duration_sec"]
                        for r in current_attempts
                        if r["duration_sec"] is not None
                    ],
                    0.5,
                ),
                "attempt_latency_p95_sec": _percentile(
                    [
                        r["duration_sec"]
                        for r in current_attempts
                        if r["duration_sec"] is not None
                    ],
                    0.95,
                ),
                "correct_per_sec": run_windows[0]["correct_per_sec"]
                if len(run_windows) == 1
                and len(history)
                == len(
                    [
                        r
                        for r in current_attempts
                        if r["window_id"] == run_windows[0]["window_id"]
                    ]
                )
                else None,
            }
            counts = {}
            for field in ("input_tokens", "output_tokens", "cost_usd"):
                values = [r[field] for r in current_attempts if r[field] is not None]
                counts[field] = len(values)
                observed = [_observed_resource(r, field) for r in current_attempts]
                known = [value for value in observed if value is not None]
                summary["observed_" + field] = sum(known) if known else None
                total = (
                    sum(values)
                    if history_complete and values and len(values) == len(history)
                    else None
                )
                summary["total_" + field] = total
                summary[field + "_per_correct"] = (
                    total / base.correct if total is not None and base.correct and not continuous else None
                )
            # Outcome costs retain every execution; rescoring is already deduplicated.
            for outcome in (("correct", "incorrect", "scored", "unscored") if continuous else ("correct", "incorrect", "unscored")):
                rows = [r for r in current_attempts if (
                    "scored" if continuous and r["score_status"] == VALID_SCORE_STATUS
                    else "correct" if r["score_status"] == VALID_SCORE_STATUS and r["correct"] is True
                    else "incorrect" if r["score_status"] == VALID_SCORE_STATUS and r["correct"] is False
                    else "unscored"
                ) == outcome]
                costs = {"run": label, "outcome": outcome, "attempts": len(rows)}
                for field in ("input_tokens", "output_tokens", "cost_usd", "duration_sec"):
                    values = [r[field] for r in rows if r[field] is not None]
                    observed = [_observed_resource(r, field) for r in rows]
                    known = [value for value in observed if value is not None]
                    costs["observed_" + field] = sum(known) if known else (0 if not rows else None)
                    costs["total_" + field] = (
                        sum(values) if history_complete and len(values) == len(rows) else None
                    )
                    costs["missing_" + field] = len(rows) - len(values)
                outcomes.append(costs)
            summaries.append(summary)
            coverage[label] = {
                "attempts": len(history),
                "samples": len(base.results),
                "missing_samples": base.missing_samples,
                "execution_history_verified": history_complete,
                "usage_observed_attempts": counts,
                "timed_attempts": sum(
                    r["duration_sec"] is not None for r in current_attempts
                ),
                "timed_samples": len(elapsed),
                "outcome_counts": dict(
                    Counter(r.get("score_status") for r in base.results)
                ),
                "latency_population": "all recorded attempts and samples with common clocks, including failures/timeouts; unfinished attempts absent",
                "sample_boundary": "first worker admission to last solve termination, including retry/resume gaps; wall-clock timestamps",
                "throughput_boundary": "per dispatch window including inline scoring and task cleanup; never cumulative sample seconds",
                "internal_retries": "harness-internal retries are included only where native totals include them",
                "diagnostics": diagnostics,
            }
        return Measurement(
            {
                "summary": summaries,
                "attempts": attempts,
                "samples": samples,
                "windows": windows,
                "outcomes": outcomes,
                "requests": requests,
            },
            [
                Figure(
                    "workflow_latency",
                    "summary",
                    "barh",
                    "run",
                    "sample_latency_p95_sec",
                    "Workflow P95 latency",
                    "Run",
                    "Seconds",
                ),
                Figure(
                    "workflow_output_cost",
                    "summary",
                    "barh",
                    "run",
                    "output_tokens_per_correct",
                    "All-attempt output tokens per correct result",
                    "Run",
                    "Output tokens / correct",
                ),
            ],
            coverage,
        )
