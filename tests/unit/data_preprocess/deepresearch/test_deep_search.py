"""Synthetic fixtures only: never publish real benchmark questions or answers."""

from __future__ import annotations

import base64
import csv
import hashlib
import json
from pathlib import Path

import pytest

from alphadiana.data_preprocess.io import read_records
from alphadiana.data_preprocess.deepresearch.deep_search import prepare


def encrypt(value: str, *, hashed: bool = True) -> str:
    key = hashlib.sha256(b"synthetic-key").digest() if hashed else b"synthetic-key"
    return base64.b64encode(
        bytes(byte ^ key[i % len(key)] for i, byte in enumerate(value.encode()))
    ).decode()


@pytest.mark.parametrize("benchmark", ["browsecomp", "browsecomp-zh", "xbench-ds"])
def test_official_layouts_and_private_metadata(tmp_path: Path, benchmark: str) -> None:
    hashed = benchmark != "xbench-ds"
    question = encrypt("Synthetic question?", hashed=hashed)
    answer = encrypt("Synthetic gold", hashed=hashed)
    if benchmark == "browsecomp":
        row = {"problem": question, "answer": answer, "problem_topic": "synthetic"}
    elif benchmark == "browsecomp-zh":
        row = {"Question": question, "Answer": answer, "Topic": encrypt("Test topic")}
    else:
        row = {"prompt": question, "answer": answer, "id": "3", "reference_steps": "secret"}
    row["canary"] = "synthetic-key"
    path = tmp_path / ("input.xlsx" if benchmark == "browsecomp-zh" else "input.csv")
    if path.suffix == ".xlsx":
        openpyxl = pytest.importorskip("openpyxl")
        book = openpyxl.Workbook()
        book.active.append(list(row))
        book.active.append(list(row.values()))
        book.save(path)
        book.close()
    else:
        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
    kwargs = dict(
        benchmark=benchmark,
        input_path=path,
        dataset_version="fixture",
        output_root=tmp_path / "prepared",
        output_format="jsonl",
    )
    result = prepare(**kwargs)
    public = read_records(result.public_splits["test"])[0]
    private = read_records(result.private_splits["test"])[0]
    assert public["statement"] == "Synthetic question?"
    assert private["answer"] == "Synthetic gold"
    assert private["grader_id"] == f"{benchmark}_official"
    assert public["task_uid"] == private["task_uid"]
    serialized = json.dumps(public)
    for secret in ("Synthetic gold", "canary", "reference_steps", "synthetic-key"):
        assert secret not in serialized
    if benchmark == "browsecomp-zh":
        assert json.loads(private["extra"])["source_metadata"]["Topic"] == "Test topic"
    assert prepare(**kwargs).build_id == result.build_id


def gaia_row(identifier: str, filename: str = "") -> dict:
    return {
        "task_id": identifier,
        "Question": "Synthetic question?",
        "Final answer": "gold",
        "file_name": filename,
        "Level": 2,
        "Annotator Metadata": {"Steps": "private reasoning"},
    }


def test_gaia_attachment_metadata_and_explicit_subset(tmp_path: Path) -> None:
    path = tmp_path / "validation.json"
    path.write_text(json.dumps([gaia_row("a"), gaia_row("b", "attachment.pdf")]))
    kwargs = dict(
        benchmark="gaia",
        input_path=path,
        dataset_version="2023",
        output_root=tmp_path / "prepared",
        encoding="plaintext",
        output_format="jsonl",
    )
    all_rows = prepare(**kwargs)
    subset = prepare(**kwargs, gaia_subset="text-only")
    assert all_rows.dataset_name == "gaia"
    assert subset.dataset_name == "gaia-text-only"
    assert len(read_records(all_rows.public_splits["validation"])) == 2
    assert len(read_records(subset.public_splits["validation"])) == 1
    public = all_rows.public_splits["validation"].read_text()
    assert "private reasoning" not in public
    assert "attachment.pdf" not in public
    private = read_records(all_rows.private_splits["validation"])[1]
    assert json.loads(private["extra"])["source_metadata"]["file_name"] == "attachment.pdf"
    subset_private = read_records(subset.private_splits["validation"])[0]
    selection = json.loads(subset_private["extra"])["preparation"]
    assert selection["input_count"] == 2
    assert selection["selected_count"] == 1


@pytest.mark.parametrize("defect", ["hidden_answer", "missing_filename", "duplicate_id"])
def test_gaia_rejects_invalid_exports(tmp_path: Path, defect: str) -> None:
    row = gaia_row("a")
    if defect == "hidden_answer":
        row["Final answer"] = ""
    elif defect == "missing_filename":
        del row["file_name"]
    rows = [row, row] if defect == "duplicate_id" else [row]
    path = tmp_path / "input.json"
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError):
        prepare(
            benchmark="gaia",
            input_path=path,
            dataset_version="fixture",
            output_root=tmp_path / "prepared",
            encoding="plaintext",
            output_format="jsonl",
        )
    assert not list((tmp_path / "prepared").rglob("manifest.json"))


def test_failed_decryption_does_not_publish(tmp_path: Path) -> None:
    path = tmp_path / "input.json"
    path.write_text(json.dumps([{"problem": "???", "answer": "???", "canary": "key"}]))
    with pytest.raises(ValueError, match="decryption failed"):
        prepare(
            benchmark="browsecomp",
            input_path=path,
            dataset_version="fixture",
            output_root=tmp_path / "prepared",
            output_format="jsonl",
        )
    assert not list((tmp_path / "prepared").rglob("manifest.json"))


@pytest.mark.parametrize(
    "source",
    [
        "task_id,Question,Final answer,file_name,file_name\na,Q?,gold,attachment.pdf,\n",
        "task_id,Question,Final answer,file_name\na,Q?,gold\n",
        "task_id,Question,Final answer,file_name\na,Q?,gold,,extra\n",
    ],
)
def test_malformed_gaia_csv_cannot_publish_a_text_only_subset(tmp_path: Path, source: str):
    path = tmp_path / "validation.csv"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="CSV"):
        prepare(
            benchmark="gaia",
            input_path=path,
            dataset_version="fixture",
            output_root=tmp_path / "prepared",
            encoding="plaintext",
            gaia_subset="text-only",
            output_format="jsonl",
        )
    assert not list((tmp_path / "prepared").rglob("manifest.json"))
