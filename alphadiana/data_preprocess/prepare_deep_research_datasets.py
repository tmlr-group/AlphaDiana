"""Prepare local DeepResearch Bench, DeepResearchGym, and DeepConsult data."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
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
    canonical_json,
    prepare_dataset,
    raw_digest,
    task_uid,
)
from alphadiana.data_preprocess.csv_records import parse_csv_records
from alphadiana.data_preprocess.io import read_records
from alphadiana.data_preprocess.prepare_deep_research import prepare as prepare_bench

BENCHMARKS = ("deepresearch-bench", "deepresearchgym", "deepconsult")


def _text(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty text field: {key}")
    return value


def _id(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip():
        raise ValueError("record id must be a non-empty string or integer")
    return str(value).strip()


def _read(path: Path, sources: dict[str, dict[str, str]], label: str) -> list[dict[str, Any]]:
    data = path.read_bytes()
    sources[label] = {"uri": path.as_uri(), "sha256": hashlib.sha256(data).hexdigest()}
    if data.startswith(b"version https://git-lfs.github.com/spec/v1"):
        raise ValueError(f"Git LFS pointer is not dataset content; fetch the LFS file: {path}")
    if path.suffix.lower() != ".csv":
        return read_records(path)
    return parse_csv_records(data.decode("utf-8-sig"))


def _gym_rows(input_path: Path, reference_path: Path, sources: dict) -> list[dict]:
    if not reference_path.is_dir():
        raise ValueError("DeepResearchGym --reference-path must be the key_point directory")
    queries = _read(input_path, sources, "queries")
    rows, seen = [], set()
    for query in queries:
        identifier = _id(query.get("id"))
        if identifier in seen:
            raise ValueError(f"duplicate record id: {identifier}")
        seen.add(identifier)
        if identifier in {".", ".."} or "/" in identifier or "\\" in identifier:
            raise ValueError(f"unsafe key-point filename id: {identifier}")
        statement = _text(query, "query")
        path = (reference_path / f"{identifier}_aggregated.json").resolve()
        if path.parent != reference_path:
            raise ValueError(f"key-point file is outside reference directory: {identifier}")
        data = path.read_bytes()
        sources[f"key_point/{path.name}"] = {
            "uri": path.as_uri(),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        reference = json.loads(data)
        if not isinstance(reference, dict):
            raise ValueError(f"key-point file must contain an object: {identifier}")
        if _text(reference, "question") != statement:
            raise ValueError(f"key-point question does not match query: {identifier}")
        points = reference.get("key_points")
        if not isinstance(points, list) or not points:
            raise ValueError(f"missing or empty key_points: {identifier}")
        numbers = set()
        for point in points:
            if not isinstance(point, dict):
                raise ValueError(f"key point must be an object: {identifier}")
            number = _id(point.get("point_number"))
            if number in numbers:
                raise ValueError(f"duplicate point_number: {identifier}/{number}")
            numbers.add(number)
            _text(point, "point_content")
        rows.append(
            {
                "id": identifier,
                "statement": statement,
                "answer": canonical_json(points),
                "query": query,
                "reference": reference,
            }
        )
    return rows


def _consult_rows(input_path: Path, reference_path: Path, sources: dict) -> list[dict]:
    # Long reports can exceed the csv module's default field size.
    previous_limit = csv.field_size_limit()
    try:
        csv.field_size_limit(max(previous_limit, 32 * 1024 * 1024))
        queries = _read(input_path, sources, "queries")
        references = _read(reference_path, sources, "references")
    finally:
        csv.field_size_limit(previous_limit)
    indexed = {}
    for reference in references:
        question = _text(reference, "question")
        if question in indexed:
            raise ValueError(f"duplicate reference question: {question[:80]}")
        _text(reference, "baseline_answer")
        indexed[question] = reference
    rows, seen = [], set()
    for query in queries:
        statement = _text(query, "query")
        if statement in seen:
            raise ValueError(f"duplicate query: {statement[:80]}")
        seen.add(statement)
        if statement not in indexed:
            raise ValueError(f"missing baseline for query: {statement[:80]}")
        reference = indexed[statement]
        rows.append(
            {
                # The upstream query CSV has no IDs. Keep identity independent of row order.
                "id": hashlib.sha256(statement.encode("utf-8")).hexdigest(),
                "statement": statement,
                "answer": reference["baseline_answer"],
                "query": query,
                # A published candidate report is not evaluation gold.
                "reference": {k: v for k, v in reference.items() if k != "candidate_answer"},
            }
        )
    extra = indexed.keys() - seen
    if extra:
        raise ValueError(f"reference file contains {len(extra)} unmatched questions")
    return rows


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
    """Prepare one benchmark without downloading data or running evaluation."""
    if benchmark not in BENCHMARKS:
        raise ValueError(f"unsupported benchmark: {benchmark}")
    if benchmark == "deepresearch-bench":
        return prepare_bench(
            input_path=input_path,
            reference_path=reference_path,
            dataset_version=dataset_version,
            output_root=output_root,
            output_format=output_format,
            if_exists=if_exists,
        )
    input_path = Path(input_path).expanduser().resolve()
    reference_path = Path(reference_path).expanduser().resolve()
    if input_path == reference_path:
        raise ValueError("query and reference inputs must be different")
    sources: dict[str, dict[str, str]] = {}
    if benchmark == "deepresearchgym":
        rows = _gym_rows(input_path, reference_path, sources)
        answer_type, grader_id = "key_points", "deepresearchgym_official"
    else:
        rows = _consult_rows(input_path, reference_path, sources)
        answer_type, grader_id = "reference_report", "deepconsult_official"
    if not rows:
        raise ValueError("source contains no records")
    source_hash = raw_digest({name: value["sha256"] for name, value in sources.items()})

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        return PreparedExample(
            task_uid=task_uid(context.source_id, raw["id"]),
            source_id=context.source_id,
            source_record_id=raw["id"],
            source_order=context.source_order,
            split=context.split,
            statement=raw["statement"],
            domain="deep_research",
            answer=raw["answer"],
            answer_type=answer_type,
            grader_id=grader_id,
            extra={
                "benchmark": benchmark,
                "evaluation_status": "grader_not_integrated",
                "source_metadata": {
                    "query": {k: v for k, v in raw["query"].items() if k != "query"},
                    "reference": {
                        k: v
                        for k, v in raw["reference"].items()
                        if k not in {"question", "key_points", "baseline_answer"}
                    },
                },
            },
            source_uri=input_path.as_uri(),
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
        builder_name="deep_research_datasets",
        builder_version="1",
        source_rows={"test": rows},
        build_options={"sources": sources, "evaluation_status": "grader_not_integrated"},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", choices=BENCHMARKS, required=True)
    parser.add_argument("--input-path", type=Path, required=True)
    parser.add_argument("--reference-path", type=Path, required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--output-format", choices=("parquet", "jsonl", "json"), default="parquet")
    parser.add_argument("--if-exists", choices=("reuse", "refresh", "error"), default="reuse")
    print(prepare(**vars(parser.parse_args())).manifest_path)


if __name__ == "__main__":
    main()
