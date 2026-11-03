"""Prepare local DeepResearch Bench data."""

from __future__ import annotations

import argparse
import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    NormalizeContext,
    OutputFormat,
    PreparedDataset,
    PreparedExample,
    prepare_dataset,
    raw_digest,
    task_uid,
)
from alphadiana.data_preprocess.io import read_records


def _text(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty text field: {key}")
    return value


def _index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed = {}
    for row in rows:
        value = row.get("id")
        if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).strip():
            raise ValueError("record id must be a non-empty string or integer")
        key = str(value).strip()
        if key in indexed:
            raise ValueError(f"duplicate record id: {key}")
        indexed[key] = row
    if not indexed:
        raise ValueError("source contains no records")
    return indexed


def prepare(
    *,
    input_path: Path,
    reference_path: Path,
    dataset_version: str,
    output_root: Path,
    benchmark: str = "deepresearch-bench",
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
) -> PreparedDataset:
    """Join queries and reference reports by their official IDs."""
    if benchmark != "deepresearch-bench":
        raise ValueError(f"unsupported benchmark: {benchmark}")
    paths = {
        "queries": Path(input_path).expanduser().resolve(),
        "references": Path(reference_path).expanduser().resolve(),
    }
    sources = {
        name: {"uri": path.as_uri(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for name, path in paths.items()
    }
    queries = _index(read_records(paths["queries"]))
    references = _index(read_records(paths["references"]))
    if queries.keys() != references.keys():
        missing = sorted(queries.keys() - references.keys())
        extra = sorted(references.keys() - queries.keys())
        raise ValueError(f"reference IDs do not match queries: missing={missing}, extra={extra}")
    rows = []
    for key, query in queries.items():
        reference = references[key]
        if _text(query, "prompt") != _text(reference, "prompt"):
            raise ValueError(f"reference prompt does not match query: {key}")
        _text(reference, "article")
        _text(query, "topic")
        _text(query, "language")
        rows.append({"id": key, "query": query, "reference": reference})
    source_hash = raw_digest({name: source["sha256"] for name, source in sources.items()})

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        return PreparedExample(
            task_uid=task_uid(context.source_id, raw["id"]),
            source_id=context.source_id,
            source_record_id=raw["id"],
            source_order=context.source_order,
            split=context.split,
            statement=raw["query"]["prompt"],
            domain="deep_research",
            # A reference report is not an exact-match answer.
            answer=raw["reference"]["article"],
            answer_type="reference_report",
            extra={
                "benchmark": benchmark,
                "source_metadata": {
                    "query": {k: v for k, v in raw["query"].items() if k != "prompt"},
                    "reference": {
                        k: v for k, v in raw["reference"].items() if k not in {"prompt", "article"}
                    },
                },
                "evaluation_status": "grader_not_integrated",
            },
            grader_id="deepresearch_bench_official",
            source_uri=paths["queries"].as_uri(),
            source_revision=f"sha256:{source_hash}",
            dataset_license="unverified",
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return prepare_dataset(
        BuildRequest(
            dataset_name=benchmark,
            dataset_version=dataset_version,
            data_source=f"deep-research://local/{benchmark}/{source_hash}",
            revision=None,
            splits=("test",),
            output_root=Path(output_root),
            output_format=OutputFormat(output_format),
            if_exists=ExistingPolicy(if_exists),
        ),
        normalize,
        builder_name="deep_research",
        builder_version="1",
        source_rows={"test": rows},
        build_options={"sources": sources, "evaluation_status": "grader_not_integrated"},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benchmark", choices=("deepresearch-bench",), default="deepresearch-bench"
    )
    parser.add_argument("--input-path", type=Path, required=True)
    parser.add_argument("--reference-path", type=Path, required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--output-format", choices=("parquet", "jsonl", "json"), default="parquet")
    parser.add_argument("--if-exists", choices=("reuse", "refresh", "error"), default="reuse")
    result = prepare(**vars(parser.parse_args()))
    print(result.manifest_path)


if __name__ == "__main__":
    main()
