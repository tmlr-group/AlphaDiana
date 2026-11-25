"""Tests for DeepResearch Bench preparation using synthetic data."""

import json
from importlib import import_module
from pathlib import Path

import pytest

from alphadiana.data_preprocess.command_api import get_builder
from alphadiana.data_preprocess.io import read_records
from alphadiana.data_preprocess.research.deep_research_bench import prepare


@pytest.mark.parametrize(
    ("builder", "module"),
    [
        ("prepare_deep_research", "deep_research_bench"),
        ("prepare_deep_research_datasets", "deep_research_datasets"),
        ("prepare_deep_search", "deep_search"),
    ],
)
def test_research_builders_keep_their_existing_entry_points(builder, module):
    canonical = import_module(f"alphadiana.data_preprocess.research.{module}")
    assert get_builder(builder) is canonical
    assert import_module(f"alphadiana.data_preprocess.{builder}") is canonical


@pytest.fixture
def inputs(tmp_path: Path) -> dict:
    queries = [
        {"id": 1, "prompt": "Research topic A.", "topic": "Science", "language": "en"},
        {"id": 2, "prompt": "研究主题 B。", "topic": "History", "language": "zh"},
    ]
    references = [
        {"id": str(row["id"]), "prompt": row["prompt"], "article": f"Private report {row['id']}"}
        for row in reversed(queries)
    ]
    query_path, reference_path = tmp_path / "query.jsonl", tmp_path / "reference.jsonl"
    for path, rows in ((query_path, queries), (reference_path, references)):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return {
        "input_path": query_path,
        "reference_path": reference_path,
        "dataset_version": "fixture",
        "output_root": tmp_path / "prepared",
        "output_format": "jsonl",
    }


@pytest.mark.parametrize("output_format", ["json", "jsonl"])
def test_join_privacy_and_reuse(inputs: dict, output_format: str) -> None:
    inputs["output_format"] = output_format
    result = prepare(**inputs)
    public = read_records(result.public_splits["test"])
    private = read_records(result.private_splits["test"])
    assert [row["source_record_id"] for row in public] == ["1", "2"]
    assert public[1]["statement"] == "研究主题 B。"
    assert all(row["domain"] == "deep_research" for row in public)
    assert [row["answer"] for row in private] == ["Private report 1", "Private report 2"]
    assert [row["task_uid"] for row in public] == [row["task_uid"] for row in private]
    assert private[0]["answer_type"] == "reference_report"
    assert private[0]["grader_id"] == "deepresearch_bench_official"
    assert "Private report" not in json.dumps(public)
    assert "source_metadata" not in public[0]
    assert json.loads(private[0]["extra"])["source_metadata"]["query"]["language"] == "en"
    assert prepare(**inputs).build_id == result.build_id
    reference_path = inputs["reference_path"]
    reference_path.write_text(
        reference_path.read_text().replace("Private report", "Updated report")
    )
    # A changed reference must not silently reuse an earlier build.
    with pytest.raises(ValueError):
        prepare(**inputs)
    changed = prepare(**inputs, if_exists="refresh")
    assert changed.build_id != result.build_id
    assert (
        read_records(changed.private_splits["test"])[0]["source_revision"]
        != private[0]["source_revision"]
    )


@pytest.mark.parametrize(
    "defect",
    ["empty", "duplicate", "boolean_id", "missing", "extra", "prompt", "article", "language"],
)
def test_invalid_data_does_not_publish(inputs: dict, defect: str) -> None:
    is_query = defect in {"empty", "duplicate", "boolean_id", "language"}
    path = inputs["input_path" if is_query else "reference_path"]
    rows = read_records(path)
    if defect == "empty":
        rows = []
    elif defect == "duplicate":
        rows.append(rows[0])
    elif defect == "boolean_id":
        rows[0]["id"] = True
    elif defect == "missing":
        rows.pop()
    elif defect == "extra":
        rows.append({**rows[0], "id": 3})
    else:
        rows[0][defect] = " " if defect != "prompt" else "Wrong prompt"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError):
        prepare(**inputs)
    assert not list(inputs["output_root"].rglob("manifest.json"))
