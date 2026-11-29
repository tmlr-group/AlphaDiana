"""Declared continuous benchmark scores, separate from binary correctness."""

from __future__ import annotations

import math


def continuous_contract(record: dict) -> dict | None:
    metadata = record.get("score_metadata")
    contract = metadata.get("score_contract") if isinstance(metadata, dict) else None
    if contract is None:
        contract = record.get("score_contract")
    return (
        contract
        if isinstance(contract, dict) and contract.get("kind") == "continuous"
        else None
    )


def is_measured_continuous(record: dict) -> bool:
    contract = continuous_contract(record)
    if (
        not contract
        or contract.get("schema_version") != 1
        or record.get("correct") is not None
    ):
        return False
    primary = contract.get("primary_metric")
    metadata = record.get("score_metadata")
    metrics = metadata.get("metrics") if isinstance(metadata, dict) else None
    score = record.get("score")
    return (
        isinstance(primary, str)
        and bool(primary.strip())
        and isinstance(metrics, dict)
        and primary in metrics
        and all(
            isinstance(k, str)
            and k.strip()
            and type(v) in (int, float)
            and math.isfinite(v)
            for k, v in metrics.items()
        )
        and type(score) in (int, float)
        and math.isfinite(score)
        and score == metrics[primary]
    )


def resolve_score_contract(records: list[dict], manifest: dict) -> dict:
    declared = manifest.get("score_contract")
    contracts = [c for r in records if (c := continuous_contract(r)) is not None]
    if isinstance(declared, dict) and declared.get("kind") == "continuous":
        contracts.append(declared)
    if not contracts:
        return {"schema_version": 1, "kind": "binary", "primary_metric": "accuracy"}
    first = contracts[0]
    if any(c != first for c in contracts) or any(
        type(r.get("correct")) is bool and continuous_contract(r) is None
        for r in records
    ):
        raise ValueError(
            "A run cannot mix incompatible binary/continuous score contracts"
        )
    if (
        first.get("schema_version") != 1
        or not isinstance(first.get("primary_metric"), str)
        or not first["primary_metric"].strip()
    ):
        raise ValueError("Invalid continuous score contract")
    return dict(first)


def aggregate_continuous(records: list[dict]) -> dict[str, dict]:
    values = {}
    for record in records:
        if not is_measured_continuous(record):
            continue
        for name, value in record["score_metadata"]["metrics"].items():
            values.setdefault(name, []).append(float(value))
    return {
        name: {
            "count": len(items),
            "mean": sum(items) / len(items),
            "min": min(items),
            "max": max(items),
        }
        for name, items in sorted(values.items())
    }
