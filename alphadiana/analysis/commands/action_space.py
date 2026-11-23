"""Offline action-space analysis operations."""

from __future__ import annotations

from pathlib import Path

from alphadiana.analysis.actions.action_space_report import (
    render_markdown_report,
    write_feature_csv,
    write_json,
)
from alphadiana.analysis.actions.features import (
    build_record_feature_rows,
    cluster_analysis_views,
)
from alphadiana.results.reader import load_run_bundle
from alphadiana.results.statistics import compute_reliability_summary


def analyze(
    *, results_dir: Path = Path("results"), run_id: str, max_clusters: int = 4,
) -> dict[str, Path]:
    bundle = load_run_bundle(results_dir, run_id)
    rows = build_record_feature_rows(bundle)
    reliability = compute_reliability_summary(bundle.records, bundle.manifest)
    clusters = cluster_analysis_views(rows, max_clusters=max_clusters)

    run_dir = results_dir / run_id
    output_paths = {
        "features_csv": run_dir / "action_space_features.csv",
        "clusters_json": run_dir / "action_space_clusters.json",
        "reliability_json": run_dir / "action_space_reliability.json",
        "report_md": run_dir / "action_space_report.md",
    }
    output_files = {
        name: f"{run_id}/{path.name}" for name, path in output_paths.items()
    }
    cluster_payload = {
        "run_id": run_id,
        "data_view": "all_attempts",
        "feature_level": "record",
        "views": clusters,
    }
    reliability_payload = {
        "run_id": run_id,
        "metrics": reliability,
    }
    markdown = render_markdown_report(bundle, reliability, clusters, output_files)

    write_feature_csv(rows, output_paths["features_csv"])
    write_json(cluster_payload, output_paths["clusters_json"])
    write_json(reliability_payload, output_paths["reliability_json"])
    output_paths["report_md"].parent.mkdir(parents=True, exist_ok=True)
    output_paths["report_md"].write_text(markdown, encoding="utf-8")

    return output_paths
