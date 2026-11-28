"""Preparation contracts using synthetic upstream-shaped records."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from alphadiana.data_preprocess.io import read_records
from alphadiana.data_preprocess.deepresearch.deep_research_bench import prepare as prepare_bench
from alphadiana.data_preprocess.deepresearch.deep_research_datasets import prepare


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture(params=["deepresearchgym", "deepconsult"])
def inputs(tmp_path, request):
    benchmark = request.param
    query = tmp_path / "queries.jsonl"
    if benchmark == "deepresearchgym":
        query.write_text(json.dumps({"id": 7, "query": "Research question"}) + "\n")
        reference = tmp_path / "key_point"
        reference.mkdir()
        (reference / "7_aggregated.json").write_text(
            json.dumps(
                {
                    "question": "Research question",
                    "key_points": [
                        {
                            "point_number": 1,
                            "point_content": "Private evidence",
                            "original_point_number": [2],
                        }
                    ],
                }
            )
        )
    else:
        query = tmp_path / "queries.csv"
        write_csv(query, ["query"], [{"query": 'Research question, "quoted"\nsecond line'}])
        reference = tmp_path / "responses.csv"
        write_csv(
            reference,
            ["question", "baseline_answer", "candidate_answer"],
            [
                {
                    "question": 'Research question, "quoted"\nsecond line',
                    "baseline_answer": "Private evidence " + "x" * 150000,
                    "candidate_answer": "Candidate must not be gold",
                }
            ],
        )
    return dict(
        benchmark=benchmark,
        input_path=query,
        reference_path=reference,
        dataset_version="fixture",
        output_root=tmp_path / "prepared",
        output_format="jsonl",
    )


@pytest.mark.parametrize("output_format", ["json", "jsonl", "parquet"])
def test_prepare_privacy_and_reuse(inputs, output_format):
    if output_format == "parquet":
        pytest.importorskip("pyarrow")
    result = prepare(**{**inputs, "output_format": output_format})
    public = read_records(result.public_splits["test"])
    private = read_records(result.private_splits["test"])
    assert len(public) == len(private) == 1
    assert public[0]["task_uid"] == private[0]["task_uid"]
    assert "Private evidence" not in json.dumps(public)
    assert "Candidate must not be gold" not in json.dumps(private)
    assert private[0]["grader_id"] == inputs["benchmark"] + "_official"
    if inputs["benchmark"] == "deepresearchgym":
        assert private[0]["answer_type"] == "key_points"
        assert json.loads(private[0]["answer"])[0]["original_point_number"] == [2]
    else:
        assert private[0]["answer_type"] == "reference_report"
        assert len(private[0]["answer"]) > 150000
    assert prepare(**{**inputs, "output_format": output_format}).build_id == result.build_id


def test_changed_reference_requires_refresh(inputs):
    result = prepare(**inputs)
    path = inputs["reference_path"]
    if path.is_dir():
        path = path / "7_aggregated.json"
    path.write_text(
        path.read_text(encoding="utf-8-sig").replace("Private evidence", "New evidence")
    )
    with pytest.raises(ValueError):
        prepare(**inputs)
    assert prepare(**inputs, if_exists="refresh").build_id != result.build_id


def test_empty_queries_do_not_publish(inputs):
    inputs["input_path"].write_text("query\n" if inputs["benchmark"] == "deepconsult" else "")
    with pytest.raises(ValueError):
        prepare(**inputs)
    assert not list(inputs["output_root"].rglob("manifest.json"))


def test_duplicate_queries_do_not_publish(inputs):
    path = inputs["input_path"]
    if inputs["benchmark"] == "deepresearchgym":
        path.write_text(path.read_text() * 2)
    else:
        write_csv(path, ["query"], [{"query": "same"}, {"query": "same"}])
        write_csv(
            inputs["reference_path"],
            ["question", "baseline_answer"],
            [{"question": "same", "baseline_answer": "ref"}],
        )
    with pytest.raises(ValueError, match="duplicate"):
        prepare(**inputs)
    assert not list(inputs["output_root"].rglob("manifest.json"))


@pytest.mark.parametrize(
    "defect", ["question", "empty", "duplicate", "missing", "unsafe", "boolean"]
)
def test_gym_invalid_reference(tmp_path, defect):
    query = tmp_path / "q.json"
    reference = tmp_path / "key_point"
    reference.mkdir()
    row = {"id": "1", "query": "Question"}
    data = {"question": "Question", "key_points": [{"point_number": 1, "point_content": "secret"}]}
    if defect == "question":
        data["question"] = "Other"
    elif defect == "empty":
        data["key_points"] = []
    elif defect == "duplicate":
        data["key_points"] *= 2
    elif defect == "unsafe":
        row["id"] = "../1"
    elif defect == "boolean":
        row["id"] = True
    if defect != "missing":
        (reference / "1_aggregated.json").write_text(json.dumps(data))
    query.write_text(json.dumps([row]))
    with pytest.raises((ValueError, FileNotFoundError)):
        prepare(
            benchmark="deepresearchgym",
            input_path=query,
            reference_path=reference,
            dataset_version="fixture",
            output_root=tmp_path / "out",
            output_format="json",
        )
    assert not list((tmp_path / "out").rglob("manifest.json"))


@pytest.mark.parametrize(
    "defect", ["missing", "extra", "duplicate", "blank", "lfs", "header", "width"]
)
def test_consult_invalid_reference(tmp_path, defect):
    query, ref = tmp_path / "q.csv", tmp_path / "r.csv"
    write_csv(query, ["query"], [{"query": "Question"}])
    rows = [{"question": "Question", "baseline_answer": "baseline"}]
    if defect == "missing":
        rows = []
    elif defect == "extra":
        rows.append({"question": "Other", "baseline_answer": "baseline"})
    elif defect == "duplicate":
        rows *= 2
    elif defect == "blank":
        rows[0]["baseline_answer"] = " "
    write_csv(ref, ["question", "baseline_answer"], rows)
    if defect == "lfs":
        ref.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:abc\n")
    elif defect == "header":
        ref.write_text("question,question\nQuestion,baseline\n")
    elif defect == "width":
        ref.write_text("question,baseline_answer\nQuestion,baseline,extra\n")
    with pytest.raises(ValueError):
        prepare(
            benchmark="deepconsult",
            input_path=query,
            reference_path=ref,
            dataset_version="fixture",
            output_root=tmp_path / "out",
            output_format="jsonl",
        )
    assert not list((tmp_path / "out").rglob("manifest.json"))


def test_bench_compatibility(tmp_path):
    query, ref = tmp_path / "q.json", tmp_path / "r.json"
    query.write_text(json.dumps([{"id": 1, "prompt": "Q", "topic": "T", "language": "en"}]))
    ref.write_text(json.dumps([{"id": 1, "prompt": "Q", "article": "A"}]))
    args = dict(
        input_path=query,
        reference_path=ref,
        dataset_version="fixture",
        output_root=tmp_path / "out",
        output_format="jsonl",
    )
    assert prepare(**args).manifest_path == prepare_bench(**args).manifest_path


def test_cli(inputs):
    command = [sys.executable, "-m", "alphacore_cli.evaluation.data_prepare_deep_research_datasets"]
    for key, value in inputs.items():
        command.extend(["--" + key.replace("_", "-"), str(value)])
    result = subprocess.run(command, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()).is_file()


def test_consult_ids_survive_reordering(tmp_path):
    query, ref = tmp_path / "q.json", tmp_path / "r.json"
    queries = [{"query": "First"}, {"query": "Second"}]
    query.write_text(json.dumps(queries))
    ref.write_text(
        json.dumps(
            [
                {"question": "Second", "baseline_answer": "second reference"},
                {"question": "First", "baseline_answer": "first reference"},
            ]
        )
    )
    args = dict(
        benchmark="deepconsult",
        input_path=query,
        reference_path=ref,
        dataset_version="fixture",
        output_root=tmp_path / "out",
        output_format="jsonl",
    )
    first = prepare(**args)
    before = read_records(first.public_splits["test"])
    assert [row["answer"] for row in read_records(first.private_splits["test"])] == [
        "first reference",
        "second reference",
    ]
    query.write_text(json.dumps(list(reversed(queries))))
    second = prepare(**args, if_exists="refresh")
    after = read_records(second.public_splits["test"])
    assert {row["statement"]: row["source_record_id"] for row in before} == {
        row["statement"]: row["source_record_id"] for row in after
    }


def test_consult_restores_csv_limit_on_failure(tmp_path):
    query = tmp_path / "q.csv"
    query.write_text('query\n"unterminated')
    limit = csv.field_size_limit()
    with pytest.raises(csv.Error):
        prepare(
            benchmark="deepconsult",
            input_path=query,
            reference_path=tmp_path / "r.csv",
            dataset_version="fixture",
            output_root=tmp_path / "out",
        )
    assert csv.field_size_limit() == limit


def test_gym_unused_files_do_not_change_build(tmp_path):
    query, reference = tmp_path / "q.json", tmp_path / "key_point"
    reference.mkdir()
    query.write_text(json.dumps([{"id": "1", "query": "Q"}]))
    (reference / "1_aggregated.json").write_text(
        json.dumps(
            {"question": "Q", "key_points": [{"point_number": 1, "point_content": "secret"}]}
        )
    )
    args = dict(
        benchmark="deepresearchgym",
        input_path=query,
        reference_path=reference,
        dataset_version="fixture",
        output_root=tmp_path / "out",
        output_format="jsonl",
    )
    first = prepare(**args)
    (reference / "unused_aggregated.json").write_text("not valid JSON")
    assert prepare(**args).build_id == first.build_id
