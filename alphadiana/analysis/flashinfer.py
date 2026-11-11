"""Offline FlashInfer coverage report from canonical persisted Diana results."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from alphadiana.data_preprocess.flashinfer import read_manifest, select_definitions
from alphadiana.results.artifacts import Artifacts


def report(results_dir: Path, run_id: str, manifest_path: Path, stage: str) -> dict:
    """Reopen only: no model, evaluator, CUDA, or optional FlashInfer imports."""
    manifest = read_manifest(manifest_path)
    names = select_definitions(manifest, stage)
    artifacts = Artifacts(results_dir / f"{run_id}.jsonl")
    records = artifacts.records()
    by_name = {}
    for record in records:
        if (
            record.get("benchmark_name") != "flashinfer_bench"
            or record["task_id"] not in names
            or record.get("sample_index", 0) != 0
        ):
            raise ValueError(
                "Result file contains tasks outside this single-sample FlashInfer selection"
            )
        binding = record.get("task_metadata", {}).get("flashinfer", {})
        if (
            binding.get("inventory", {}).get("manifest_sha256")
            != manifest["manifest_sha256"]
            or binding.get("stage") != stage
            or binding.get("selected_definitions") != names
        ):
            raise ValueError(
                "Persisted record belongs to a different inventory or stage"
            )
        metadata = record.get("score_metadata", {}).get("flashinfer", {})
        if metadata:
            evidence_path = artifacts.file(record, "flashinfer_evaluation")
            if (
                evidence_path is None
                or json.loads(evidence_path.read_text(encoding="utf-8")) != metadata
            ):
                raise ValueError(
                    "Missing or inconsistent FlashInfer evaluation artifact"
                )
            if metadata.get("category") != "candidate_format_error":
                trace_path = artifacts.file(record, "flashinfer_traces")
                if trace_path is None:
                    raise ValueError("Missing FlashInfer trace artifact")
                traces = json.loads(trace_path.read_text(encoding="utf-8"))
                if (
                    "observed_traces" in metadata
                    and len(traces) != metadata["observed_traces"]
                ):
                    raise ValueError(
                        "FlashInfer trace count differs from saved evaluation"
                    )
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
        "expected_definitions": len(names),
        "recorded_definitions": len(by_name),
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
