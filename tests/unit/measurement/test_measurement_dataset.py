"""B-side HLE pool, protected labels and aggregate-report tests."""

from __future__ import annotations

import json
import sys
from dataclasses import replace

import pytest
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult

from alphadiana.measurement.calibration import CalibrationManifest
from alphadiana.measurement.contracts import (
    JudgeIdentity,
    JudgmentResult,
    MeasurementUsage,
)
from alphadiana.measurement.commands import read_solver_records as _read_solver_records
from alphacore_cli.evaluation.measurement_data import main as build_main
from alphadiana.measurement.dataset import (
    HLEEvaluationDataset,
    build_hle_evaluation_dataset,
    label_hle_answer,
    summarize_exact_match_audit,
)
from alphadiana.measurement.evaluation import evaluate_measurements
from alphacore_cli.evaluation.measurement_evaluation import main as evaluate_main

REVISION = "0bc83643672d4f68a5f89998617a639d85e7318b"


def _task(name: str, answer: str, answer_type: str, category: str) -> BenchmarkTask:
    return BenchmarkTask(
        task_id=f"hle_verified_{name}",
        problem=f"Question {name}?",
        ground_truth=answer,
        metadata={
            "source": "skylenage/HLE-Verified",
            "revision": REVISION,
            "item_id": name,
            "answer_type": answer_type,
            "category": category,
        },
    )


def _dataset():
    tasks = (
        _task("mc", "B", "multipleChoice", "math"),
        _task("exact", "42", "exactMatch", "science"),
        _task("held", "A", "multipleChoice", "math"),
    )
    records = (
        {
            "item_id": "mc",
            "sample_index": 0,
            "predicted": r"\boxed{B}",
            "trajectory": [{"role": "assistant", "content": "worked\u0085it\u2028out\u2029now"}],
            "solver_source": "opencode",
        },
        {
            "task_id": "hle_verified_mc",
            "sample_index": 1,
            "predicted": "C",
            "trajectory": [],
            "solver_source": "zeroclaw",
            "score": 1.0,
            "ground_truth": "MUST_NOT_LEAK",
            "scorer_metadata": {"reference_answer": "MUST_NOT_LEAK"},
        },
        {
            "problem": "Question exact?",
            "sample_index": 0,
            "predicted": r"\boxed{42}",
            "trajectory": [],
            "solver_source": "opencode",
        },
        {
            "item_id": "exact",
            "sample_index": 1,
            "predicted": "",
            "trajectory": [{"role": "assistant", "content": "abandoned"}],
            "solver_source": "zeroclaw",
        },
        {
            "item_id": "held",
            "sample_index": 0,
            "predicted": "Answer: A",
            "trajectory": [],
            "solver_source": "supplementary-qwen",
        },
        {
            "item_id": "outside-hle",
            "predicted": "A",
            "solver_source": "opencode",
        },
    )
    return build_hle_evaluation_dataset(
        tasks,
        records,
        dataset_revision=REVISION,
        calibration_item_ids=("mc", "exact"),
        holdout_item_ids=("held",),
    )


@pytest.mark.parametrize("answer", ["B", "(B)", r"\boxed{B}", "Answer: B"])
def test_multiple_choice_format_variants_reuse_diana_normalization(answer):
    assert label_hle_answer(_task("mc", "B", "multipleChoice", "math"), answer).correct


def test_builder_aligns_ids_and_problem_text_without_leaking_protected_fields(tmp_path):
    dataset = _dataset()
    assert len(dataset.calibration_requests) == 4
    assert len(dataset.holdout_requests) == 1
    assert dataset.dropped_outside_hle == 1
    labels = {sample.sample_id: sample for sample in dataset.samples}
    assert labels["hle_verified_mc:0"].ground_truth_correct
    assert not labels["hle_verified_mc:1"].ground_truth_correct
    assert labels["hle_verified_exact:0"].ground_truth_correct
    assert labels["hle_verified_exact:1"].matching_rule == "no_answer"
    assert labels["hle_verified_held:0"].ground_truth_correct
    for request in dataset.calibration_requests + dataset.holdout_requests:
        public = request.to_json()
        assert "MUST_NOT_LEAK" not in public
        assert "ground_truth" not in public
        assert '"score"' not in public

    output = tmp_path / "frozen"
    dataset.write(output)
    reloaded = HLEEvaluationDataset.read(output)
    assert reloaded == dataset
    assert CalibrationManifest.read(output / "runner-manifest.json") == dataset.manifest
    public = (output / "calibration-requests.jsonl").read_text()
    protected = (output / "protected-manifest.json").read_text()
    assert "ground_truth_correct" not in public
    assert "ground_truth_correct" in protected
    assert json.loads(protected)["manifest"]["dataset_revision"] == REVISION


def test_existing_hle_plugin_tasks_need_no_per_task_revision():
    task = _task("mc", "B", "multipleChoice", "math")
    task.metadata.pop("revision")
    rebuilt = build_hle_evaluation_dataset(
        (task,),
        (
            {
                "item_id": "mc",
                "sample_index": 0,
                "predicted": "B",
                "solver_source": "opencode",
            },
            {
                "item_id": "mc",
                "sample_index": 1,
                "predicted": "A",
                "solver_source": "zeroclaw",
            },
        ),
        dataset_revision=REVISION,
        calibration_item_ids=("mc",),
        holdout_item_ids=(),
    )
    assert rebuilt.dataset_revision == REVISION


def test_exact_match_mismatch_audit_is_calibration_only_and_requires_review():
    audit = _dataset().exact_match_audit(
        (
            _task("mc", "B", "multipleChoice", "math"),
            _task("exact", "42", "exactMatch", "science"),
            _task("held", "A", "multipleChoice", "math"),
        ),
        sample_size=2,
    )
    assert audit["population"] == 1
    assert [row["sample_id"] for row in audit["rows"]] == ["hle_verified_exact:1"]
    assert audit["rows"][0]["reference_answer"] == "42"
    assert audit["rows"][0]["solver_final_answer"] == ""
    with pytest.raises(ValueError, match="boolean label_noise"):
        summarize_exact_match_audit(audit)
    audit["rows"][0]["label_noise"] = False
    summary = summarize_exact_match_audit(audit)
    assert summary["estimated_noise_rate"] == 0.0


def test_builder_rejects_split_overlap_images_and_duplicate_samples():
    task = _task("mc", "B", "multipleChoice", "math")
    record = {"item_id": "mc", "predicted": "B", "solver_source": "opencode"}
    with pytest.raises(ValueError, match="overlap"):
        build_hle_evaluation_dataset(
            (task,),
            (record,),
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=("mc",),
        )
    with pytest.raises(ValueError, match="no supported text-only"):
        build_hle_evaluation_dataset(
            (replace(task, attachments={"image": b"x"}),),
            (record,),
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=(),
        )
    duplicate = {**record, "sample_index": 0}
    with pytest.raises(ValueError, match="duplicate sample"):
        build_hle_evaluation_dataset(
            (task,),
            (duplicate, duplicate),
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=(),
        )


def test_builder_rejects_unbalanced_calibration_pool():
    task = _task("mc", "B", "multipleChoice", "math")
    with pytest.raises(ValueError, match="must be balanced"):
        build_hle_evaluation_dataset(
            (task,),
            ({"item_id": "mc", "predicted": "B", "solver_source": "opencode"},),
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=(),
        )


def test_data_cli_reads_native_diana_result_store(tmp_path):
    tasks = tmp_path / "native-results" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "hle_1.json").write_text(
        json.dumps({"task_id": "hle_1", "predicted": "A", "trajectory": []})
    )
    assert _read_solver_records(tasks.parent) == [
        {"task_id": "hle_1", "predicted": "A", "trajectory": []}
    ]


def test_measurement_reads_literal_unicode_in_solver_jsonl(tmp_path):
    path = tmp_path / "solver.jsonl"
    record = {"task_id": "hle_1", "predicted": "A\u2028B\u2029C\u0085D"}
    path.write_text(json.dumps(record, ensure_ascii=False) + "\r\n", encoding="utf-8")

    assert _read_solver_records(path) == [record]


def test_data_cli_reads_actual_diana_task_arrays(tmp_path):
    task = _task("mc", "B", "multipleChoice", "math")
    store = ResultStore(str(tmp_path), "native", run_metadata={"agent_name": "opencode"})
    for index, answer in enumerate(("B", "C")):
        store.append(
            task,
            AgentResponse(answer=answer),
            ScoreResult(answer == "B", float(answer == "B"), "B", answer, "fixture"),
            sample_index=index,
        )
    rows = _read_solver_records(tmp_path / "native")
    assert [(row["sample_index"], row["predicted"]) for row in rows] == [(0, "B"), (1, "C")]
    dataset = build_hle_evaluation_dataset(
        (task,),
        rows,
        dataset_revision=REVISION,
        calibration_item_ids=("mc",),
        holdout_item_ids=(),
    )
    assert [request.solver_final_answer for request in dataset.calibration_requests] == ["B", "C"]


def test_native_solver_sources_keep_colliding_original_indices(tmp_path):
    task = _task("mc", "B", "multipleChoice", "math")
    rows = []
    for source, answer in (("opencode", "B"), ("zeroclaw", "C")):
        store = ResultStore(str(tmp_path), source, run_metadata={"agent_name": source})
        store.append(
            task,
            AgentResponse(answer=answer),
            ScoreResult(answer == "B", float(answer == "B"), "B", answer, "fixture"),
            sample_index=7,
        )
        rows.extend(_read_solver_records(tmp_path / source))
    dataset = build_hle_evaluation_dataset(
        (task,),
        rows,
        dataset_revision=REVISION,
        calibration_item_ids=("mc",),
        holdout_item_ids=(),
    )
    assert [request.sample_id for request in dataset.calibration_requests] == [
        "hle_verified_mc:0",
        "hle_verified_mc:1",
    ]
    assert [(sample.solver_source, sample.source_sample_index) for sample in dataset.samples] == [
        ("opencode", 7),
        ("zeroclaw", 7),
    ]
    assert [sample.ground_truth_correct for sample in dataset.samples] == [True, False]
    assert all(
        "source_sample_index" not in request.to_dict() for request in dataset.calibration_requests
    )
    output = tmp_path / "bundle"
    dataset.write(output)
    assert HLEEvaluationDataset.read(output) == dataset
    with pytest.raises(ValueError, match="duplicate sample"):
        build_hle_evaluation_dataset(
            (task,),
            [rows[0], rows[0], rows[1]],
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=(),
        )


def _identity(request, arm):
    return JudgeIdentity(
        model="gpt-5.6",
        reasoning="high",
        instructions_digest="a" * 64,
        pi_version="0.85.1" if arm == "pi" else "direct-control",
        image_digest="b" * 64,
        dataset_revision=request.dataset_revision,
        item_id=request.item_id,
        solver_record_digest=request.solver_record_digest,
        arm=arm,
    )


def _records(dataset):
    labels = {sample.sample_id: sample.ground_truth_correct for sample in dataset.samples}
    rows = []
    for arm in ("pi", "direct"):
        for repeat in range(3):
            for request in dataset.calibration_requests:
                execution_id = f"{arm}-{repeat}-{request.sample_id}"
                identity = _identity(request, arm)
                if arm == "pi" and request.sample_id == "hle_verified_mc:0" and repeat == 2:
                    result = JudgmentResult.invalid(
                        sample_id=request.sample_id,
                        identity=identity,
                        reason="provider_error",
                        error="controlled outage",
                        usage=MeasurementUsage(wall_seconds=2.0),
                        execution_id=execution_id,
                    )
                else:
                    predicted = labels[request.sample_id]
                    if arm == "pi" and request.sample_id == "hle_verified_exact:1" and repeat == 0:
                        predicted = True
                    result = JudgmentResult(
                        sample_id=request.sample_id,
                        valid=True,
                        verdict="correct" if predicted else "incorrect",
                        rationale="fixture verdict",
                        evidence=("solver final answer",),
                        judge_identity=identity,
                        usage=MeasurementUsage(10, 5, 1, 0, 1.0 + repeat),
                        execution_id=execution_id,
                    )
                rows.append({"arm": arm, "repeat": repeat, "result": result.to_dict()})
    return rows


def test_full_accuracy_report_includes_false_accepts_consistency_strata_cost_and_latency():
    dataset = _dataset()
    report = evaluate_measurements(
        dataset,
        _records(dataset),
        pricing_per_million={"input": 1.0, "output": 2.0},
    )
    assert report["split"] == "calibration"
    assert report["holdout_executed"] is False
    assert report["judge_identities"]["pi"]["model"] == "gpt-5.6"
    assert "item_id" not in report["judge_identities"]["pi"]
    assert len(report["report_digest"]) == 64

    pi = report["arms"]["pi"]
    assert pi["measurements"] == 12
    assert pi["valid"] == 11
    assert pi["invalid_rate"] == pytest.approx(1 / 12)
    assert pi["accuracy"] == pytest.approx(10 / 11)
    assert pi["conservative_accuracy"] == pytest.approx(10 / 12)
    assert pi["confusion_matrix"] == {
        "true_accept": 5,
        "true_reject": 5,
        "false_accept": 1,
        "false_reject": 0,
    }
    assert pi["false_accepts"] == 1
    assert pi["balanced_accuracy"] == pytest.approx((1 + 5 / 6) / 2)
    assert pi["invalid_reasons"] == {"provider_error": 1}
    assert pi["consistency"]["pairwise_agreement"] == pytest.approx(0.8)
    assert pi["consistency"]["unanimous_rate"] == pytest.approx(2 / 3)
    assert pi["usage"]["prompt_tokens"]["total"] == 110
    assert pi["estimated_cost_usd"] == {
        "value": None,
        "reason": "incomplete_token_usage",
    }
    assert pi["latency_seconds"]["p95"] == pytest.approx(3.0)
    assert set(pi["breakdowns"]) == {"answer_type", "category", "solver_source"}
    assert report["arms"]["direct"]["accuracy"] == 1.0
    assert report["arms"]["direct"]["estimated_cost_usd"]["value"] == pytest.approx(0.00024)
    assert report["comparison"]["pi_minus_direct_false_accepts"] == 1


def test_report_rejects_incomplete_duplicate_and_holdout_records():
    dataset = _dataset()
    records = _records(dataset)
    with pytest.raises(ValueError, match="incomplete"):
        evaluate_measurements(dataset, records[:-1])
    with pytest.raises(ValueError, match="duplicate"):
        evaluate_measurements(dataset, records + [records[0]])

    heldout = dataset.holdout_requests[0]
    result = JudgmentResult(
        sample_id=heldout.sample_id,
        valid=True,
        verdict="correct",
        rationale="must remain protected",
        evidence=("answer",),
        judge_identity=_identity(heldout, "pi"),
        execution_id="holdout-forbidden",
    )
    with pytest.raises(ValueError, match="hold-out"):
        evaluate_measurements(
            dataset,
            records + [{"arm": "pi", "repeat": 0, "result": result.to_dict()}],
        )


def test_dataset_rejects_labels_that_differ_from_frozen_manifest():
    dataset = _dataset()
    sample = dataset.samples[0]
    with pytest.raises(ValueError, match="frozen manifest"):
        replace(
            dataset, samples=(replace(sample, ground_truth_correct=False), *dataset.samples[1:])
        )


@pytest.mark.parametrize("conflict", [{"item_id": "exact"}, {"problem": "wrong question"}])
def test_builder_rejects_conflicting_solver_task_identity(conflict):
    with pytest.raises(ValueError, match="conflicting task|does not match"):
        build_hle_evaluation_dataset(
            (
                _task("mc", "B", "multipleChoice", "math"),
                _task("exact", "42", "exactMatch", "science"),
            ),
            (
                {
                    "task_id": "hle_verified_mc",
                    "predicted": "B",
                    "solver_source": "opencode",
                    **conflict,
                },
            ),
            dataset_revision=REVISION,
            calibration_item_ids=("mc", "exact"),
            holdout_item_ids=(),
        )


def test_report_rejects_model_drift_and_reused_executions():
    dataset = _dataset()
    records = _records(dataset)
    records[1]["result"]["judge_identity"]["model"] = "different-model"
    with pytest.raises(ValueError, match="identity changed"):
        evaluate_measurements(dataset, records)
    records = _records(dataset)
    records[1]["result"]["execution_id"] = records[0]["result"]["execution_id"]
    with pytest.raises(ValueError, match="execution IDs"):
        evaluate_measurements(dataset, records)


@pytest.mark.parametrize("declared_source", [None, "historical-other-source"])
def test_constructed_data_and_evaluation_cli_pipeline(tmp_path, monkeypatch, declared_source):
    tasks = tmp_path / "tasks.jsonl"
    tasks.write_text(
        "\n".join(
            json.dumps(
                {
                    "task_id": task.task_id,
                    "problem": task.problem,
                    "ground_truth": task.ground_truth,
                    "metadata": task.metadata,
                }
            )
            for task in (
                _task("mc", "B", "multipleChoice", "math"),
                _task("held", "A", "multipleChoice", "math"),
            )
        ),
        encoding="utf-8",
    )
    records = tmp_path / "solver.jsonl"
    records.write_text(
        "\n".join(
            json.dumps(
                {
                    "item_id": item,
                    "predicted": answer,
                    **({"solver_source": declared_source} if declared_source else {}),
                }
            )
            for item, answer in (("mc", "B"), ("mc", "A"), ("held", "A"))
        ),
        encoding="utf-8",
    )
    calibration = tmp_path / "calibration.json"
    calibration.write_text('["mc"]', encoding="utf-8")
    holdout = tmp_path / "holdout.json"
    holdout.write_text('["held"]', encoding="utf-8")
    output = tmp_path / "bundle"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "data_cli",
            "--tasks",
            str(tasks),
            "--solver-record",
            f"constructed={records}",
            "--calibration-ids",
            str(calibration),
            "--holdout-ids",
            str(holdout),
            "--dataset-revision",
            REVISION,
            "--output",
            str(output),
        ],
    )
    if declared_source:
        with pytest.raises(ValueError, match="source conflicts"):
            build_main()
        assert not output.exists()
        return
    assert build_main() == 0
    dataset = HLEEvaluationDataset.read(output)
    results = tmp_path / "results.jsonl"
    observed = _records(dataset)
    next(row for row in observed if row["result"]["valid"])["result"]["rationale"] += "\u2028note"
    results.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in observed), encoding="utf-8"
    )
    report = tmp_path / "evaluation.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation_cli",
            "--dataset",
            str(output),
            "--results",
            str(results),
            "--output",
            str(report),
            "--repeats",
            "3",
        ],
    )
    assert evaluate_main() == 0
    assert json.loads(report.read_text(encoding="utf-8"))["holdout_executed"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "different-model"),
        ("reasoning", "low"),
        ("instructions_digest", "c" * 64),
    ],
)
def test_report_rejects_different_control_configuration(field, value):
    dataset = _dataset()
    records = _records(dataset)
    for row in records:
        if row["arm"] == "direct":
            row["result"]["judge_identity"][field] = value
    with pytest.raises(ValueError, match="must share the frozen"):
        evaluate_measurements(dataset, records)


def test_builder_rejects_silent_holdout_loss():
    with pytest.raises(ValueError, match="no solver records"):
        build_hle_evaluation_dataset(
            (
                _task("mc", "B", "multipleChoice", "math"),
                _task("held", "A", "multipleChoice", "math"),
            ),
            (
                {"item_id": "mc", "predicted": "B", "solver_source": "fixture"},
                {"item_id": "mc", "predicted": "C", "solver_source": "fixture"},
            ),
            dataset_revision=REVISION,
            calibration_item_ids=("mc",),
            holdout_item_ids=("held",),
        )


def test_evaluation_cli_reports_all_invalid_arm_as_failure(tmp_path, monkeypatch):
    dataset = _dataset()
    bundle = tmp_path / "bundle"
    dataset.write(bundle)
    rows = _records(dataset)
    for row in rows:
        if row["arm"] == "pi":
            original = JudgmentResult.from_dict(row["result"])
            row["result"] = JudgmentResult.invalid(
                sample_id=original.sample_id,
                identity=original.judge_identity,
                reason="provider_error",
                error="constructed unavailable provider",
                execution_id=original.execution_id,
            ).to_dict()
    results = tmp_path / "results.jsonl"
    results.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    report = tmp_path / "report.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation_cli",
            "--dataset",
            str(bundle),
            "--results",
            str(results),
            "--output",
            str(report),
        ],
    )
    assert evaluate_main() == 2
    output = json.loads(report.read_text(encoding="utf-8"))
    assert output["arms"]["pi"]["accuracy"] is None
    assert output["arms"]["pi"]["invalid_rate"] == 1.0
