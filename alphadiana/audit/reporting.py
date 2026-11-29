"""Display audit completion independently of original benchmark scores."""

from collections import Counter


def summarize_audits(records):
    rows = []
    for record in records:
        audit = record.get("metadata", {}).get("audit", {})
        rows.append(
            {
                "task_id": record["task_id"],
                "sample_index": record.get("sample_index", 0),
                "outcome": audit.get("outcome", "missing"),
                "reason": audit.get("reason", "audit_not_recorded"),
                "finished": audit.get("finished", False),
            }
        )
    return {
        "counts": dict(Counter(row["outcome"] for row in rows)),
        "records": rows,
        "incomplete": not rows
        or any(
            not row["finished"]
            or row["outcome"] not in ("no_finding", "confirmed_violation")
            for row in rows
        ),
    }
