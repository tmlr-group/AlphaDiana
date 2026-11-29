"""Protected aggregate evaluation for reference-free measurement judgments."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from .contracts import JudgmentResult
from .dataset import EvaluationSample, HLEEvaluationDataset

MEASUREMENT_REPORT_SCHEMA = "alphahebe.measurement-accuracy-report.v2"
ARMS = ("pi", "direct")


def evaluate_measurements(
    dataset: HLEEvaluationDataset,
    records: Sequence[Mapping[str, object]],
    *,
    expected_repeats: int = 3,
    pricing_per_million: Mapping[str, float] | None = None,
) -> dict[str, object]:
    """Compute the complete issue #11 report without exposing item labels.

    Only calibration samples are accepted.  Any hold-out result is rejected so
    analysis code cannot become an accidental hold-out runner or leak.
    """

    if not isinstance(dataset, HLEEvaluationDataset):
        raise TypeError("dataset must be an HLEEvaluationDataset")
    if type(expected_repeats) is not int or expected_repeats < 1:
        raise ValueError("expected_repeats must be a positive integer")
    pricing = _validate_pricing(pricing_per_million)
    calibration_ids = {request.sample_id for request in dataset.calibration_requests}
    metadata = {
        sample.sample_id: sample
        for sample in dataset.samples
        if sample.sample_id in calibration_ids
    }
    parsed: dict[str, list[tuple[int, JudgmentResult]]] = {arm: [] for arm in ARMS}
    seen: set[tuple[str, int, str]] = set()
    identities: dict[str, dict] = {}
    execution_ids: set[str] = set()
    for row in records:
        if not isinstance(row, Mapping) or set(row) != {"arm", "repeat", "result"}:
            raise ValueError("measurement row must contain exactly arm, repeat and result")
        arm = row["arm"]
        repeat = row["repeat"]
        if arm not in ARMS:
            raise ValueError("measurement arm must be pi or direct")
        if (
            isinstance(repeat, bool)
            or not isinstance(repeat, int)
            or not 0 <= repeat < expected_repeats
        ):
            raise ValueError("measurement repeat is outside the frozen range")
        result = JudgmentResult.from_dict(row["result"])
        if result.sample_id not in calibration_ids:
            raise ValueError("hold-out or unknown measurement cannot enter calibration analysis")
        request = next(
            request
            for request in dataset.calibration_requests
            if request.sample_id == result.sample_id
        )
        identity = result.judge_identity
        if (
            identity.arm != arm
            or identity.dataset_revision != request.dataset_revision
            or identity.item_id != request.item_id
            or identity.solver_record_digest != request.solver_record_digest
        ):
            raise ValueError("measurement identity does not bind the frozen request")
        configuration = identity.to_dict()
        for field in ("dataset_revision", "item_id", "solver_record_digest"):
            configuration.pop(field)
        if arm in identities and identities[arm] != configuration:
            raise ValueError("judge identity changed within the frozen arm")
        identities[arm] = configuration
        key = (arm, repeat, result.sample_id)
        if key in seen:
            raise ValueError("duplicate arm/repeat/sample measurement")
        seen.add(key)
        if not result.execution_id or result.execution_id in execution_ids:
            raise ValueError("measurement execution IDs must be non-empty and unique")
        execution_ids.add(result.execution_id)
        parsed[arm].append((repeat, result))

    expected = len(calibration_ids) * expected_repeats
    for arm in ARMS:
        if len(parsed[arm]) != expected:
            raise ValueError(f"{arm} arm is incomplete: expected {expected} measurements")

    arm_reports = {
        arm: _arm_report(parsed[arm], metadata, expected_repeats, pricing) for arm in ARMS
    }
    for field in ("model", "reasoning", "instructions_digest"):
        if identities["pi"][field] != identities["direct"][field]:
            raise ValueError(f"Pi and direct arms must share the frozen {field}")
    report: dict[str, object] = {
        "schema_version": MEASUREMENT_REPORT_SCHEMA,
        "manifest_digest": dataset.manifest.digest,
        "dataset_revision": dataset.dataset_revision,
        "split": "calibration",
        "holdout_executed": False,
        "expected_repeats": expected_repeats,
        "judge_identities": identities,
        "samples": len(calibration_ids),
        "pricing_per_million_usd": pricing,
        "arms": arm_reports,
        "comparison": _comparison(arm_reports),
    }
    canonical = json.dumps(
        report, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    report["report_digest"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return report


def write_evaluation_report(path: Path, report: Mapping[str, object]) -> None:
    """Write one immutable aggregate report without item-level labels."""

    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def _arm_report(
    rows: Sequence[tuple[int, JudgmentResult]],
    metadata: Mapping[str, EvaluationSample],
    expected_repeats: int,
    pricing: Mapping[str, float] | None,
) -> dict[str, object]:
    results = [result for _, result in rows]
    report = _metrics(results, metadata, pricing=pricing)
    report["consistency"] = _consistency(rows, expected_repeats)
    report["breakdowns"] = {
        dimension: {
            value: _metrics(
                [
                    result
                    for result in results
                    if getattr(metadata[result.sample_id], dimension) == value
                ],
                metadata,
                include_usage=False,
            )
            for value in sorted(
                {getattr(metadata[result.sample_id], dimension) for result in results}
            )
        }
        for dimension in ("answer_type", "category", "solver_source")
    }
    return report


def _metrics(
    results: Sequence[JudgmentResult],
    metadata: Mapping[str, EvaluationSample],
    *,
    include_usage: bool = True,
    pricing: Mapping[str, float] | None = None,
) -> dict[str, object]:
    valid = [result for result in results if result.valid]
    invalid = len(results) - len(valid)
    confusion = {"true_accept": 0, "true_reject": 0, "false_accept": 0, "false_reject": 0}
    for result in valid:
        label = metadata[result.sample_id].ground_truth_correct
        predicted = result.verdict == "correct"
        if predicted and label:
            confusion["true_accept"] += 1
        elif not predicted and not label:
            confusion["true_reject"] += 1
        elif predicted and not label:
            confusion["false_accept"] += 1
        else:
            confusion["false_reject"] += 1
    agrees = confusion["true_accept"] + confusion["true_reject"]
    positive = confusion["true_accept"] + confusion["false_reject"]
    negative = confusion["true_reject"] + confusion["false_accept"]
    sensitivity = confusion["true_accept"] / positive if positive else None
    specificity = confusion["true_reject"] / negative if negative else None
    balanced = (
        (sensitivity + specificity) / 2
        if sensitivity is not None and specificity is not None
        else None
    )
    output: dict[str, object] = {
        "measurements": len(results),
        "valid": len(valid),
        "invalid": invalid,
        "accuracy": agrees / len(valid) if valid else None,
        "balanced_accuracy": balanced,
        "invalid_rate": invalid / len(results) if results else None,
        "conservative_accuracy": agrees / len(results) if results else None,
        "confusion_matrix": confusion,
        "false_accepts": confusion["false_accept"],
        "invalid_reasons": _invalid_reasons(results),
    }
    if include_usage:
        usage = _usage(results)
        output["usage"] = usage
        output["estimated_cost_usd"] = _cost(usage, pricing)
        output["latency_seconds"] = _latency(results)
    return output


def _invalid_reasons(results: Sequence[JudgmentResult]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for result in results:
        if not result.valid:
            counts[result.invalid_reason or "unknown"] += 1
    return dict(sorted(counts.items()))


def _consistency(
    rows: Sequence[tuple[int, JudgmentResult]], expected_repeats: int
) -> dict[str, object]:
    grouped: dict[str, list[JudgmentResult]] = defaultdict(list)
    for _, result in rows:
        grouped[result.sample_id].append(result)
    pair_agree = 0
    pair_total = 0
    all_valid = 0
    unanimous = 0
    for results in grouped.values():
        valid = [result.verdict for result in results if result.valid]
        for index, verdict in enumerate(valid):
            for other in valid[index + 1 :]:
                pair_total += 1
                pair_agree += verdict == other
        if len(valid) == expected_repeats:
            all_valid += 1
            unanimous += len(set(valid)) == 1
    return {
        "repeat_sets": len(grouped),
        "all_valid_repeat_sets": all_valid,
        "unanimous_valid_repeat_sets": unanimous,
        "unanimous_rate": unanimous / all_valid if all_valid else None,
        "pairwise_agreement": pair_agree / pair_total if pair_total else None,
        "valid_pairs": pair_total,
    }


def _usage(results: Sequence[JudgmentResult]) -> dict[str, object]:
    output: dict[str, object] = {}
    for name in ("prompt_tokens", "completion_tokens", "model_calls", "tool_calls"):
        values = [getattr(result.usage, name) for result in results]
        known = [value for value in values if value is not None]
        output[name] = {
            "total": sum(known) if known else None,
            "reported_measurements": len(known),
            "unavailable_measurements": len(values) - len(known),
        }
    return output


def _latency(results: Sequence[JudgmentResult]) -> dict[str, object]:
    values = [result.usage.wall_seconds for result in results]
    known = sorted(float(value) for value in values if value is not None)
    return {
        "mean": statistics.fmean(known) if known else None,
        "median": statistics.median(known) if known else None,
        "p95": _percentile(known, 0.95) if known else None,
        "reported_measurements": len(known),
        "unavailable_measurements": len(values) - len(known),
    }


def _validate_pricing(
    pricing: Mapping[str, float] | None,
) -> dict[str, float] | None:
    if pricing is None:
        return None
    if not isinstance(pricing, Mapping) or set(pricing) != {"input", "output"}:
        raise ValueError("pricing_per_million must contain exactly input and output")
    parsed: dict[str, float] = {}
    for name in ("input", "output"):
        value = pricing[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("pricing values must be numbers")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError("pricing values must be finite and non-negative")
        parsed[name] = value
    return parsed


def _cost(usage: Mapping[str, object], pricing: Mapping[str, float] | None) -> dict[str, object]:
    if pricing is None:
        return {"value": None, "reason": "pricing_not_supplied"}
    prompt = usage["prompt_tokens"]
    completion = usage["completion_tokens"]
    if prompt["unavailable_measurements"] or completion["unavailable_measurements"]:
        return {"value": None, "reason": "incomplete_token_usage"}
    value = (
        prompt["total"] * pricing["input"] + completion["total"] * pricing["output"]
    ) / 1_000_000
    return {"value": value, "reason": None}


def _percentile(values: Sequence[float], quantile: float) -> float:
    if not values:
        raise ValueError("percentile requires values")
    position = (len(values) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return values[lower]
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def _comparison(arms: Mapping[str, Mapping[str, object]]) -> dict[str, object]:
    pi = arms["pi"]
    direct = arms["direct"]

    def delta(name: str) -> float | None:
        left = pi[name]
        right = direct[name]
        return float(left) - float(right) if left is not None and right is not None else None

    return {
        "pi_minus_direct_accuracy": delta("accuracy"),
        "pi_minus_direct_balanced_accuracy": delta("balanced_accuracy"),
        "pi_minus_direct_invalid_rate": delta("invalid_rate"),
        "pi_minus_direct_false_accepts": int(pi["false_accepts"]) - int(direct["false_accepts"]),
        "pi_minus_direct_estimated_cost_usd": _cost_delta(pi, direct),
    }


def _cost_delta(pi: Mapping[str, object], direct: Mapping[str, object]) -> float | None:
    pi_cost = pi["estimated_cost_usd"]["value"]
    direct_cost = direct["estimated_cost_usd"]["value"]
    if pi_cost is None or direct_cost is None:
        return None
    return float(pi_cost) - float(direct_cost)


__all__ = [
    "ARMS",
    "MEASUREMENT_REPORT_SCHEMA",
    "evaluate_measurements",
    "write_evaluation_report",
]
