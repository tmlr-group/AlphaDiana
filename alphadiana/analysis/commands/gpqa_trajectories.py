"""Offline GPQA trajectory analysis operations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from alphadiana.analysis.actions.keyword_baseline import (
    extract_action_event_rows,
    inventory_corpus,
    select_directllm_baseline,
)
from alphadiana.analysis.actions.trajectories import (
    compute_outcome_conditioned_metrics,
    select_case_studies,
)
from alphadiana.analysis.actions.trajectory_report import write_trajectory_outputs
from alphadiana.results.reader import load_run_bundle

DEFAULT_OUTPUT_DIR = Path("results/phase14_gpqa_trajectory_analysis")
DEFAULT_PRIMARY_RUNS = {
    "openclaw": "full_gpqa_v2_openclaw_qwen35_27b_logprobs",
    "opencode": "full_gpqa_v2_opencode_qwen35_27b_logprobs",
    "zeroclaw": "full_gpqa_v2_zeroclaw_qwen35_27b_logprobs",
}


def analyze(
    *, results_dir: Path = Path("results"), output_dir: Path | None = None,
    measurement_summary: Path | None = None,
) -> dict[str, Path]:
    output_dir = output_dir if output_dir is not None else DEFAULT_OUTPUT_DIR
    corpus_specs: dict[str, tuple[Path, str]] = {
        harness: (results_dir, run_id)
        for harness, run_id in DEFAULT_PRIMARY_RUNS.items()
    }

    directllm = select_directllm_baseline(results_dir)
    direct_bundle = directllm.get("bundle")
    if direct_bundle is not None and directllm.get("run_id"):
        direct_results_dir, direct_bundle = _resolve_directllm_bundle(
            results_dir, str(directllm["run_id"]), direct_bundle
        )
        directllm = {
            **directllm,
            "valid_scored": sum(
                1
                for record in direct_bundle.records
                if record.get("score_status") == "valid_scored"
            ),
            "jsonl_records": len(direct_bundle.records),
            "task_records": sum(
                len(records) for records in direct_bundle.task_records.values()
            ),
        }
        corpus_specs = {
            "directllm": (direct_results_dir, str(directllm["run_id"])),
            **corpus_specs,
        }

    inventory_rows: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    for harness, (corpus_results_dir, run_id) in corpus_specs.items():
        inventory_rows.append(inventory_corpus(corpus_results_dir, run_id, harness))
        bundle = (
            direct_bundle
            if harness == "directllm" and direct_bundle is not None
            else load_run_bundle(corpus_results_dir, run_id)
        )
        event_rows.extend(extract_action_event_rows(bundle, harness=harness))

    inventory = {
        "analysis": "phase14_gpqa_trajectory_analysis",
        "corpora": inventory_rows,
        "directllm_selection": {
            key: value
            for key, value in directllm.items()
            if key
            in {"candidate", "run_id", "valid_scored", "task_records", "jsonl_records"}
        },
    }
    metrics = compute_outcome_conditioned_metrics(
        event_rows,
        inventory_rows=inventory_rows,
        measurement_summary=_load_measurement_summary(measurement_summary),
    )
    case_studies = select_case_studies(event_rows)
    output_paths = write_trajectory_outputs(
        output_dir,
        inventory=inventory,
        event_rows=event_rows,
        metrics=metrics,
        case_studies=case_studies,
    )

    return output_paths


def _resolve_directllm_bundle(results_dir: Path, run_id: str, bundle):
    if bundle.records or bundle.task_records:
        return results_dir, bundle
    packed_results_dir = results_dir / run_id
    packed_bundle = load_run_bundle(packed_results_dir, run_id)
    if packed_bundle.records or packed_bundle.task_records:
        return packed_results_dir, packed_bundle
    return results_dir, bundle


def _load_measurement_summary(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
