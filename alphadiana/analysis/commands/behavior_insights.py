"""Offline behavior insight analysis operations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from alphadiana.analysis.actions.keyword_baseline import extract_action_event_rows
from alphadiana.analysis.actions.trajectories import compute_outcome_conditioned_metrics
from alphadiana.analysis.insights.cases import select_insight_case_anchors
from alphadiana.analysis.insights.claims import build_insight_claims
from alphadiana.analysis.insights.corpus import (
    build_denominator_ledger,
    load_insight_corpus_specs,
    load_selected_task_records,
)
from alphadiana.analysis.insights.reports import write_behavior_insight_outputs
from alphadiana.results.reader import load_run_bundle

DEFAULT_OUTPUT_DIR = Path("results/phase15_behavior_insights")


def analyze(
    *, results_dir: Path = Path("results"), output_dir: Path | None = None,
    measurement_summary: Path | None = None, include_hf_synced: bool = True,
) -> dict[str, Path]:
    output_dir = output_dir if output_dir is not None else DEFAULT_OUTPUT_DIR
    measurement_summary = _load_measurement_summary(measurement_summary)
    specs = load_insight_corpus_specs(
        results_dir, include_hf_synced=include_hf_synced
    )
    denominator_rows = build_denominator_ledger(specs)
    denominator_by_label = {
        str(row.get("corpus_label") or ""): row for row in denominator_rows
    }

    selected_records: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    for spec in specs:
        row = denominator_by_label.get(spec.label)
        if not row or row.get("status") != "validated_records":
            continue
        bundle = load_run_bundle(spec.results_dir, spec.run_id)
        spec_records = [
            _record_with_spec_defaults(record, spec)
            for record in load_selected_task_records(bundle)
        ]
        selected_records.extend(spec_records)
        event_rows.extend(
            extract_action_event_rows(bundle, harness=spec.harness, records=spec_records)
        )

    metrics = compute_outcome_conditioned_metrics(
        event_rows,
        inventory_rows=denominator_rows,
        measurement_summary=measurement_summary,
    )
    case_anchors = select_insight_case_anchors(
        event_rows=event_rows,
        selected_records=selected_records,
        measurement_summary=measurement_summary,
    )
    insight_claims = build_insight_claims(
        denominator_rows=denominator_rows,
        metrics=metrics,
        measurement_summary=measurement_summary,
        case_anchors=case_anchors,
    )
    output_paths = write_behavior_insight_outputs(
        output_dir,
        denominator_rows=denominator_rows,
        event_rows=event_rows,
        insight_claims=insight_claims,
        case_anchors=case_anchors,
    )

    return output_paths


def _load_measurement_summary(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _record_with_spec_defaults(record: Mapping[str, Any], spec) -> dict[str, Any]:
    enriched = dict(record)
    enriched.setdefault("run_id", spec.run_id)
    enriched.setdefault("harness", spec.harness)
    return enriched
