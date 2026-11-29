"""Retain dataset/environment ownership when a saved task becomes a case."""

import hashlib
import json

from alphacore.storage import read_bytes

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import SOURCE_LIMIT


def saved_task_origin(root, source, record, *, db):
    try:
        raw = read_bytes(
            root, source["run_id"] + "/run_manifest.json", limit=SOURCE_LIMIT
        )
    except FileNotFoundError:
        raw = None
    manifest = json.loads(raw) if raw is not None else {}
    contract = manifest.get("task_contract") or {}
    if contract:
        if contract.get("schema") != "diana.task-contract.v1":
            raise ValueError("Unsupported saved task contract")
        for kind in ("benchmark", "scorer", "environment"):
            component = contract.get(kind)
            if (
                not isinstance(component, dict)
                or not isinstance(component.get("config"), dict)
                or component.get("configuration_state")
                not in {"complete", "redacted", "unavailable"}
                or (component.get("name") is None and kind != "environment")
            ):
                raise ValueError("Incomplete saved task contract")
        if contract["environment"].get("restart_mode") != "fresh_task_only":
            raise ValueError("Unsupported saved environment restoration mode")
    scorer = contract.get("scorer") or {}
    if scorer and scorer["name"] != record.get("scorer_name"):
        raise ValueError("Source scorer and task contract disagree")
    if scorer and scorer["configuration_state"] != "complete":
        raise ValueError(
            "Source scorer configuration was redacted; an admitted scoring binding is required"
        )
    if (
        scorer
        and "scorer_config" in record
        and record["scorer_config"] != scorer["config"]
    ):
        raise ValueError("Source scorer settings have conflicting authorities")
    metadata = record.get("task_metadata") or {}
    prepared = metadata.get("prepared_example")
    prepared_origin = None
    if prepared is not None:
        from alphadiana.data_preprocess.core import PreparedExample

        example = PreparedExample.model_validate(prepared)
        if example.task_uid != record["task_id"]:
            freeze_id = metadata.get("review_freeze")
            row = db.execute(
                "SELECT body FROM freezes WHERE id=?", (freeze_id,)
            ).fetchone()
            frozen = json.loads(row["body"]) if row else {}
            if (
                not row
                or contracts.digest(frozen) != freeze_id
                or not any(
                    case["id"] == record["task_id"]
                    and case["version"] == metadata.get("review_case_version")
                    and case["task_metadata"].get("prepared_example") == prepared
                    for case in frozen.get("cases", [])
                )
            ):
                raise ValueError("Prepared task identity differs from the saved source")
        prepared_origin = {
            key: getattr(example, key)
            for key in (
                "task_uid",
                "source_id",
                "source_record_id",
                "source_revision",
                "split",
                "raw_digest",
                "grader_id",
            )
        }
        prepared_origin["ownership"] = "canonical_prepared_dataset"
    environment = contract.get("environment") or {
        "name": None,
        "config": {},
        "configuration_state": "unknown",
        "restart_mode": "fresh_task_only",
    }
    origin = {
        "schema": "diana.case-origin.v1",
        "source": source,
        "source_manifest_sha256": hashlib.sha256(raw).hexdigest()
        if raw is not None
        else None,
        "input_sha256": contracts.digest(record.get("problem")),
        "benchmark": contract.get("benchmark")
        or {"name": manifest.get("benchmark_name"), "config": {}},
        "prepared": prepared_origin,
        "environment": environment,
        "scorer": scorer,
    }
    return origin


def public_origin(case):
    origin = case.get("task_origin")
    if origin is None:
        return None
    environment = origin["environment"]
    return {
        "schema": origin["schema"],
        "source_manifest_sha256": origin["source_manifest_sha256"],
        "prepared": origin["prepared"],
        "benchmark": {"name": origin["benchmark"]["name"]},
        "relationship": "curated_case"
        if origin["input_sha256"] == contracts.digest(case["problem"])
        else "derived_case",
        "environment": {
            key: environment[key]
            for key in ("name", "configuration_state", "restart_mode")
        },
        "environment_config_sha256": contracts.digest(environment["config"]),
    }
