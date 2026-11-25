"""Public campaign identities and populations from existing result authorities."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter

from alphadiana.analysis.measurements import Measurement, measured_usage
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.statistics import RunStatistics

_RUNTIME_FIELDS = {
    "harness",
    "version",
    "opencode_version",
    "runtime",
    "image",
    "recipe_id",
    "requested_installer_digest",
}


def population(statistics):
    return {
        "planned_samples": statistics.expected_sample_count
        if "expected_sample_count" in statistics.manifest
        else None,
        "attempted_samples": len(
            {(r["task_id"], r.get("sample_index", 0)) for r in statistics.history}
        ),
        "completed_samples": len(statistics.results),
        "completed_basis": "published_terminal_outcomes_including_failures",
        "valid_scored_samples": len(statistics.valid),
        "published_attempt_records": len(statistics.history),
        "missing_samples": statistics.missing_samples,
        "score_statuses": dict(
            sorted(Counter(r["score_status"] for r in statistics.results).items())
        ),
    }


def run_facts(source, statistics):
    """Project canonical latest samples; retries retain separate history counts."""
    manifest = statistics.manifest
    declared = (
        manifest.get("config_metadata", {}).get("metadata", {}).get("campaign_plan")
    )
    campaign = None
    binding_state = "not_applicable"
    if declared is not None:
        if not isinstance(declared, dict) or declared.get("schema_version") != 1:
            raise ValueError("unsupported recorded campaign identity")
        campaign = {
            key: declared.get(key)
            for key in ("campaign_id", "variant_id", "configuration_digest")
        }
        raw = source.campaign_binding()
        if raw is None:
            binding_state = "unavailable"
        else:
            binding = json.loads(raw)
            if any(binding.get(key) != value for key, value in declared.items()) or (
                binding.get("task_ids") != manifest.get("expected_task_ids")
                or binding.get("runtime_identity") != manifest.get("agent_identity")
            ):
                raise ReviewConflict(
                    "campaign binding differs from the saved run manifest"
                )
            binding_state = "verified_recorded_binding"
            campaign.update(
                binding_sha256=hashlib.sha256(raw).hexdigest(),
                task_content_digest=binding.get("task_content_digest"),
                runtime_identity_status=binding.get(
                    "runtime_identity_status", "unavailable"
                ),
            )
    identity = manifest.get("agent_identity")
    runtime = (
        {key: identity[key] for key in _RUNTIME_FIELDS if key in identity}
        if isinstance(identity, dict)
        else None
    )
    installations, output_tokens, durations, usage_errors = [], [], [], []
    for record in statistics.results:
        receipt = (record.get("metadata") or {}).get("opencode_installation")
        if isinstance(receipt, dict) and isinstance(receipt.get("actual_version"), str):
            installations.append(
                {
                    "task_id": record["task_id"],
                    "sample_index": record.get("sample_index", 0),
                    "attempt_id": record.get("attempt_id"),
                    "actual_version": receipt["actual_version"],
                    "requested_version": receipt.get("requested_version"),
                }
            )
        try:
            measured = measured_usage(source, record)
        except (ValueError, OSError) as error:
            usage_errors.append(
                {
                    "task_id": record["task_id"],
                    "sample_index": record.get("sample_index", 0),
                    "error_type": type(error).__name__,
                }
            )
        else:
            if measured.output_tokens is not None:
                output_tokens.append(measured.output_tokens)
        duration = record.get("wall_time_sec")
        if type(duration) in {int, float} and math.isfinite(duration) and duration >= 0:
            durations.append(duration)

    def aggregate(values):
        known = sum(values) if values else None
        return {
            "value": known
            if len(values) == len(statistics.results) and values
            else None,
            "partial_sum": known,
            "observed_samples": len(values),
            "total_samples": len(statistics.results),
        }

    return {
        "run_id": getattr(source, "run_id", None)
        or manifest.get("run_id")
        or source.path.stem,
        "campaign": campaign,
        "binding_state": binding_state,
        "runtime_identity": runtime,
        "runtime_identity_sha256": hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if identity is not None
        else None,
        "observed_software": installations,
        "declared_agent_version": manifest.get("agent_version"),
        "population": population(statistics),
        "resources": {
            "population": "canonical_latest_samples",
            "output_tokens": aggregate(output_tokens),
            "seconds": aggregate(durations),
            "usage_errors": usage_errors,
        },
    }


class Campaigns:
    name = "campaigns"

    def measure(self, artifacts):
        variants = []
        for source in artifacts:
            statistics = RunStatistics.from_records(
                source.records(latest=False), source.manifest()
            )
            variants.append(run_facts(source, statistics))
        return Measurement(
            tables={"variants": variants},
            coverage={
                v["run_id"]: {
                    "binding_state": v["binding_state"],
                    "population": v["population"],
                }
                for v in variants
            },
        )
