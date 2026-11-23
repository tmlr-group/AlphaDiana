"""Descriptive client-visible metrics; failed streams never become fast successes."""

import math
from collections import Counter


def percentile(values, fraction=0.95):
    """Nearest-rank percentile, including small samples without interpolation."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


def jain(values):
    return (
        sum(values) ** 2 / (len(values) * sum(x * x for x in values))
        if any(values)
        else None
    )


def summarize(records, duration, slo, tenants):
    successes = [r for r in records if r["outcome"] == "completed"]
    qualified = [
        r
        for r in successes
        if r["ttft_seconds"] <= slo["ttft_seconds"]
        and r["tpot_seconds"] is not None
        and r["tpot_seconds"] <= slo["tpot_seconds"]
        and r["end_to_end_seconds"] <= slo["end_to_end_seconds"]
    ]
    per_tenant = {}
    for tenant in tenants:
        rows = [r for r in successes if r["tenant"] == tenant]
        per_tenant[tenant] = {
            "completed": len(rows),
            "output_tokens": sum(r["completion_tokens"] for r in rows),
            "ttft_p95_seconds": percentile([r["ttft_seconds"] for r in rows]),
            "tpot_p95_seconds": percentile(
                [r["tpot_seconds"] for r in rows if r["tpot_seconds"] is not None]
            ),
        }
    return {
        "requests": len(records),
        "outcomes": dict(Counter(r["outcome"] for r in records)),
        "duration_seconds": duration,
        "requests_per_second": len(successes) / duration,
        "output_tokens_per_second": sum(r["completion_tokens"] for r in successes)
        / duration,
        "slo_qualified_requests_per_second": len(qualified) / duration,
        "slo_qualified_requests": len(qualified),
        "ttft_p95_seconds": percentile([r["ttft_seconds"] for r in successes]),
        "tpot_p95_seconds": percentile(
            [r["tpot_seconds"] for r in successes if r["tpot_seconds"] is not None]
        ),
        "end_to_end_p95_seconds": percentile(
            [r["end_to_end_seconds"] for r in successes]
        ),
        "per_tenant": per_tenant,
        "completion_jain_index": jain([v["completed"] for v in per_tenant.values()]),
        "output_token_jain_index": jain(
            [v["output_tokens"] for v in per_tenant.values()]
        ),
        "replica_completions": dict(Counter(r["replica"] for r in successes)),
    }
