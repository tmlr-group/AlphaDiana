"""Prepare local official Deep Search benchmarks."""

from __future__ import annotations

import argparse
import base64
import hashlib
from collections.abc import Mapping
from datetime import date, datetime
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
from alphadiana.data_preprocess.csv_records import parse_csv_records
from alphadiana.data_preprocess.io import read_records

# Foreign field names belong here; persistence and public/private separation
# remain owned by core. These grader identities are reserved, not registered.
FIELDS = {
    "browsecomp": ("problem", "answer", None),
    "browsecomp-zh": ("Question", "Answer", None),
    "gaia": ("Question", "Final answer", "task_id"),
    "xbench-ds": ("prompt", "answer", "id"),
}


def _text(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty text field: {key}")
    return value.strip()


def _decrypt(value: str, password: str, *, hashed_key: bool) -> str:
    key = hashlib.sha256(password.encode()).digest() if hashed_key else password.encode()
    encrypted = base64.b64decode(value, validate=True)
    return bytes(byte ^ key[i % len(key)] for i, byte in enumerate(encrypted)).decode("utf-8")


def _read_source(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".csv":
        return parse_csv_records(path.read_bytes().decode("utf-8-sig"))
    if path.suffix.lower() == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ImportError(
                "XLSX input requires openpyxl; install examples/deep_search/requirements-data.txt"
            ) from exc
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = iter(workbook.active.values)
            header = next(rows)
            if any(not isinstance(key, str) or not key for key in header):
                raise ValueError("XLSX headers must be non-empty strings")
            if len(set(header)) != len(header):
                raise ValueError("XLSX has duplicate headers")
            return [
                {
                    key: value.isoformat() if isinstance(value, (date, datetime)) else value
                    for key, value in zip(header, row, strict=True)
                }
                for row in rows
                if any(value is not None for value in row)
            ]
        finally:
            workbook.close()
    return read_records(path)


def prepare(
    *,
    benchmark: str,
    input_path: Path,
    dataset_version: str,
    output_root: Path,
    encoding: str = "encrypted",
    gaia_subset: str = "all",
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
) -> PreparedDataset:
    """Normalize an export with content provenance; GAIA accepts validation only.

    GAIA attachment references are retained as private metadata, not staged or
    supplied to an agent. ``text-only`` is an explicitly named derived subset.
    Benchmark evaluator integration is separate from this preparation entry point.
    """
    if benchmark not in FIELDS:
        raise ValueError(f"unsupported benchmark: {benchmark}")
    if encoding not in {"encrypted", "plaintext"}:
        raise ValueError("encoding must be encrypted or plaintext")
    if gaia_subset not in {"all", "text-only"}:
        raise ValueError("gaia_subset must be all or text-only")
    if benchmark != "gaia" and gaia_subset != "all":
        raise ValueError("gaia_subset applies only to GAIA")
    if benchmark == "gaia" and encoding != "plaintext":
        raise ValueError("GAIA requires encoding=plaintext and an authorized validation export")
    path = Path(input_path).expanduser().resolve()
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    rows = _read_source(path)
    if not rows:
        raise ValueError("source contains no records")
    question_key, answer_key, id_key = FIELDS[benchmark]
    # Validate before filtering: a hidden-answer test export must not be
    # silently relabelled as a validation subset.
    for index, row in enumerate(rows):
        try:
            _text(row, question_key)
            _text(row, answer_key)
            if benchmark == "gaia":
                _text(row, "task_id")
                if "file_name" not in row or not isinstance(row["file_name"], str):
                    raise ValueError("GAIA requires the file_name column, including empty strings")
        except ValueError as exc:
            raise ValueError(f"{benchmark} row {index}: {exc}") from exc
    selected = [row for row in rows if gaia_subset != "text-only" or not row["file_name"].strip()]
    if not selected:
        raise ValueError("selection contains no records")
    split = "validation" if benchmark == "gaia" else "test"
    dataset_name = benchmark + ("-text-only" if gaia_subset == "text-only" else "")

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        statement, answer = _text(raw, question_key), _text(raw, answer_key)
        if encoding == "encrypted":
            password = _text(raw, "canary")
            try:
                statement = _decrypt(statement, password, hashed_key=benchmark != "xbench-ds")
                answer = _decrypt(answer, password, hashed_key=benchmark != "xbench-ds")
            except (ValueError, UnicodeError) as exc:
                raise ValueError(
                    f"{benchmark} row {context.source_order}: decryption failed"
                ) from exc
        if id_key is None:
            # No official id: digest of the source record is stable across reordering.
            record_id = raw_digest(raw)
        else:
            value = raw.get(id_key)
            if (
                isinstance(value, bool)
                or not isinstance(value, (str, int))
                or not str(value).strip()
            ):
                raise ValueError(f"invalid record id: {id_key}")
            record_id = str(value).strip()
        metadata = {
            key: value for key, value in raw.items() if key not in {question_key, answer_key}
        }
        if benchmark == "browsecomp-zh" and encoding == "encrypted" and raw.get("Topic"):
            metadata["Topic"] = _decrypt(_text(raw, "Topic"), password, hashed_key=True)
        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            statement=statement,
            domain="deep_search",
            answer=answer,
            extra={
                "benchmark": benchmark,
                "source_metadata": metadata,
                "preparation": {
                    "gaia_subset": gaia_subset,
                    "input_count": len(rows),
                    "selected_count": len(selected),
                    "evaluation_status": "grader_not_integrated",
                },
            },
            grader_id=f"{benchmark}_official",
            source_uri=path.as_uri(),
            source_revision=f"sha256:{source_hash}",
            dataset_license="unverified",
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return prepare_dataset(
        BuildRequest(
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            data_source=f"deep-search://local/{benchmark}/{source_hash}",
            revision=None,
            splits=(split,),
            output_root=Path(output_root),
            output_format=OutputFormat(output_format),
            if_exists=ExistingPolicy(if_exists),
        ),
        normalize,
        builder_name="deep_search",
        builder_version="1",
        source_rows={split: selected},
        build_options={
            "encoding": encoding,
            "gaia_subset": gaia_subset,
            "source_sha256": source_hash,
            "source_uri": path.as_uri(),
            "input_count": len(rows),
            "selected_count": len(selected),
            "evaluation_status": "grader_not_integrated",
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", choices=tuple(FIELDS), required=True)
    parser.add_argument("--input-path", type=Path, required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--encoding", choices=("encrypted", "plaintext"), default="encrypted")
    parser.add_argument("--gaia-subset", choices=("all", "text-only"), default="all")
    parser.add_argument("--output-format", choices=("parquet", "jsonl", "json"), default="parquet")
    parser.add_argument("--if-exists", choices=("reuse", "refresh", "error"), default="reuse")
    result = prepare(**vars(parser.parse_args()))
    print(result.manifest_path)


if __name__ == "__main__":
    main()
