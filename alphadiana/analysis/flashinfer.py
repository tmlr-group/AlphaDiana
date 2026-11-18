"""Offline FlashInfer coverage report from canonical persisted Diana results."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from alphadiana.data_preprocess.flashinfer import read_manifest, select_definitions
from alphadiana.results.artifacts import Artifacts


def verify_reused_record(record: dict, manifest: dict, stage: str) -> None:
    """Require an unchanged original record, including its artifact references."""
    reuse = record["flashinfer_reuse"]
    source = Artifacts(Path(reuse["source"]))
    if stage != "full" or source.result_digest() != reuse["sha256"]:
        raise ValueError(
            "FlashInfer reuse source changed or is not a full-stage import"
        )
    originals = [
        r for r in source.records(latest=False) if r["task_id"] == record["task_id"]
    ]
    if len(originals) != 1:
        raise ValueError("Smoke reuse requires exactly one original attempt")
    original = originals[0]
    binding = original.get("task_metadata", {}).get("flashinfer", {})
    if (
        binding.get("stage") != "smoke10"
        or binding.get("selected_definitions")
        != select_definitions(manifest, "smoke10")
        or original["task_id"] not in select_definitions(manifest, "smoke10")
        or original.get("score_status") != "valid_scored"
    ):
        raise ValueError("Invalid original smoke record")
    expected = {
        **original,
        "artifact_origin": str(source.artifact_root(original)),
        "flashinfer_reuse": reuse,
    }
    if record != expected:
        raise ValueError("Reused record differs from original smoke evidence")


def verify_evaluation(artifacts: Artifacts, record: dict, manifest: dict) -> None:
    """Reconcile saved scores with the candidate and official workload traces."""
    from alphadiana.benchmarks.flashinfer_bench.scorer import (
        make_solution,
        summarize_traces,
    )
    from alphadiana.harness.base import AgentResponse

    metadata = record.get("score_metadata", {}).get("flashinfer", {})
    if not metadata:
        if record.get("score_status") == "valid_scored":
            raise ValueError("Scored FlashInfer record has no evaluation evidence")
        return

    def read(key):
        path = artifacts.file(record, key)
        if path is None:
            raise ValueError(f"Missing FlashInfer artifact: {key}")
        return json.loads(path.read_text(encoding="utf-8"))

    if read("flashinfer_evaluation") != metadata:
        raise ValueError("Inconsistent FlashInfer evaluation artifact")
    binding = record["task_metadata"]["flashinfer"]
    name = record["task_id"]
    response = AgentResponse(
        answer=record.get("answer"),
        raw_output=record.get("raw_output", ""),
        response_json=record.get("response_json", {}),
        finish_reason=record.get("finish_reason", ""),
    )
    try:
        solution = make_solution(response, name, binding["language"])
    except ValueError:
        if (
            metadata.get("category") != "candidate_format_error"
            or record.get("correct") is not False
            or record.get("score") != 0
        ):
            raise ValueError("Candidate format and recorded score disagree") from None
        return
    if metadata.get("category") == "candidate_format_error":
        raise ValueError("Valid candidate mislabeled as a format error")
    if read("flashinfer_solution") != solution:
        raise ValueError("Saved solution differs from the generated candidate")
    traces = read("flashinfer_traces")
    summary = summarize_traces(
        name, manifest["workloads"][name], solution["name"], traces
    )
    if metadata.get("category") == "infrastructure_or_adapter":
        if record.get("score_status") == "valid_scored":
            raise ValueError("Infrastructure failure cannot have a valid score")
        return
    if any(metadata.get(key) != value for key, value in summary.items()):
        raise ValueError("Official traces differ from saved evaluation")
    if summary["scorable"]:
        passed = summary["definition_passed"]
        if (
            record.get("score_status") != "valid_scored"
            or record.get("correct") is not passed
            or record.get("score") != float(passed)
        ):
            raise ValueError("Official traces differ from recorded score")
    elif record.get("score_status") == "valid_scored":
        raise ValueError("Incomplete traces cannot have a valid score")


def report(results_dir: Path, run_id: str, manifest_path: Path, stage: str) -> dict:
    """Reopen only: no model, evaluator, CUDA, or optional FlashInfer imports."""
    manifest = read_manifest(manifest_path)
    names = select_definitions(manifest, stage)
    artifacts = Artifacts(results_dir / f"{run_id}.jsonl")
    records = artifacts.records()
    by_name = {}
    for record in records:
        if "flashinfer_reuse" in record:
            verify_reused_record(record, manifest, stage)
        if (
            record.get("benchmark_name") != "flashinfer_bench"
            or record["task_id"] not in names
            or record.get("sample_index", 0) != 0
        ):
            raise ValueError(
                "Result file contains tasks outside this single-sample FlashInfer selection"
            )
        binding = record.get("task_metadata", {}).get("flashinfer", {})
        if binding.get("inventory", {}).get("manifest_sha256") != manifest[
            "manifest_sha256"
        ] or (
            "flashinfer_reuse" not in record
            and (
                binding.get("stage") != stage
                or binding.get("selected_definitions") != names
            )
        ):
            raise ValueError(
                "Persisted record belongs to a different inventory or stage"
            )
        verify_evaluation(artifacts, record, manifest)
        by_name[record["task_id"]] = record
    definitions, workload_rows, speedups = [], [], []
    for name in names:
        record = by_name.get(name)
        metadata = (record or {}).get("score_metadata", {}).get("flashinfer", {})
        valid = record is not None and record.get("score_status") == "valid_scored"
        passed = (
            valid
            and record.get("correct") is True
            and metadata.get("definition_passed") is True
        )
        definitions.append(
            {
                "definition": name,
                "passed": passed,
                "score_status": (record or {}).get("score_status", "not_run"),
                "category": metadata.get("category", "not_run"),
                "generation_time_sec": metadata.get("generation_time_sec"),
                "scoring_queue_time_sec": metadata.get("scoring_queue_time_sec"),
                "evaluation_wall_time_sec": metadata.get("evaluation_wall_time_sec"),
                "compilation_time_sec": metadata.get("compilation_time_sec"),
            }
        )
        observed = {row["uuid"]: row for row in metadata.get("workloads", [])}
        for trace in manifest["workloads"][name]:
            uid = trace["workload"]["uuid"]
            row = observed.get(
                uid,
                {
                    "uuid": uid,
                    "status": "NOT_EVALUATED",
                    "category": metadata.get("category", "not_run"),
                },
            )
            workload_rows.append({"definition": name, **row})
            # Speed is conditional on a complete, valid all-workload definition
            # pass; failed subsets cannot inflate the headline performance.
            if passed and row.get("category") == "passed":
                speedups.append(row["speedup_factor"])
    all_passed = sum(d["passed"] for d in definitions)
    return {
        "run_id": run_id,
        "manifest_sha256": manifest["manifest_sha256"],
        "stage": stage,
        "dataset_revision": manifest["dataset_revision"],
        "benchmark_revision": manifest["benchmark_revision"],
        "target_gpu": manifest["target_gpu"],
        "eligibility": manifest["eligibility"],
        "total_inventory_definitions": len(manifest["definitions"]),
        "inventory_status_counts": dict(
            Counter(r["status"] for r in manifest["eligibility"].values())
        ),
        "expected_definitions": len(names),
        "recorded_definitions": len(by_name),
        "reused_definitions": sum("flashinfer_reuse" in r for r in by_name.values()),
        "all_workloads_passed_definitions": all_passed,
        "definition_coverage": all_passed / len(names),
        "expected_workloads": len(workload_rows),
        "workload_categories": dict(Counter(r["category"] for r in workload_rows)),
        "workload_statuses": dict(Counter(r["status"] for r in workload_rows)),
        "performance_workloads": len(speedups),
        "performance_definition_coverage": all_passed / len(names),
        "geomean_speedup_on_fully_passing_definitions": (
            math.exp(sum(math.log(s) for s in speedups) / len(speedups))
            if speedups
            else None
        ),
        "definitions": definitions,
        "workloads": workload_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results_dir", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", choices=("smoke10", "full"), required=True)
    args = parser.parse_args()
    result = report(args.results_dir, args.run_id, args.manifest, args.stage)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
