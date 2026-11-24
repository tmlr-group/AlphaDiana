"""Constructed golden cases preserve the two existing AIME protocols."""

import json

import pytest

from alphadiana.benchmarks.aime.benchmark import AIMEBenchmark, PreparedAIMEBenchmark
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.data_preprocess.prepare_aime import prepare
from alphadiana.harness.base import AgentResponse
from alphadiana.results.status import infer_score_status, is_valid_completed_record
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.statistics import compute_reliability_summary
from alphadiana.results.store import ResultStore
from alphadiana.scorer.integer import IntegerAnswerScorer, check_integer_answer
from alphadiana.scorer.numeric import NumericScorer


@pytest.mark.parametrize(
    "text, expected_integer, expected_numeric",
    [
        ("204", True, True),
        ("0204", None, True),
        ("204.0", None, True),
        ("+204", True, True),
        ("204.00001", None, True),
        ("408/2", None, True),
        ("20400%", None, True),
        ("204 kg", None, True),
        ("answer is 204.00001", True, True),
        (r"\boxed{204.0}", True, True),
        (r"\boxed{1} then \boxed{204}", True, True),
        ("<think>204</think><answer>205</answer>", False, False),
        ('{"answer":"0204"}', True, True),
        ("", None, False),
        ("no answer", None, False),
    ],
)
def test_versioned_integer_pipeline_and_legacy_numeric_are_distinct(
    text, expected_integer, expected_numeric
):
    task = BenchmarkTask("golden", "Return the answer", "204")
    response = AgentResponse(text)
    integer = IntegerAnswerScorer().score(task, response)
    assert integer.correct is expected_integer
    assert integer.score == (None if expected_integer is None else float(expected_integer))
    assert integer.metadata["protocol"] == "apollo.integer_answer.v1"
    assert NumericScorer().score(task, response).correct is expected_numeric


@pytest.mark.parametrize("value", ["204", "0204", "204.0", "+204", "$204$", "answer: 204"])
def test_integer_checker_accepts_whole_value_normalization(value):
    assert check_integer_answer(value, "204") is True


def test_integer_checker_preserves_wrong_unscoreable_and_oversized_values():
    assert check_integer_answer("205", "204") is False
    assert check_integer_answer("204 is not justified", "204") is None
    assert check_integer_answer("9" * 5000, "204") is None
    result = IntegerAnswerScorer().score(
        BenchmarkTask("large", "Return an integer", "204"),
        AgentResponse("\\boxed{" + "9" * 5000 + "}"),
    )
    assert result.correct is None and result.score is None


def test_unscoreable_integer_is_not_completed_or_a_scored_zero():
    task = BenchmarkTask("missing", "Return an integer", "204")
    score = IntegerAnswerScorer().score(task, AgentResponse("unknown"))
    record = {"correct": score.correct, "score": score.score, "score_metadata": score.metadata}
    assert infer_score_status(record) == "unscored"
    assert not is_valid_completed_record(record)


def test_prepared_aime_preserves_id_priority_and_projects_public_input(tmp_path, monkeypatch):
    row = {"id": "apollo-id", "problem_idx": "diana-id", "problem": "Return two", "answer": "002", "secret": "PRIVATE_SENTINEL"}
    source = tmp_path / "source.jsonl"
    source.write_text(json.dumps(row) + "\n")
    prepared = prepare(data_source=str(source), dataset_name="aime_fixture", output_root=tmp_path / "data", output_format="jsonl")
    benchmark = PreparedAIMEBenchmark()
    task = benchmark.load_tasks({"dataset_name": "aime_fixture", "root": tmp_path / "data"})[0]
    assert task.metadata["source_record_id"] == "apollo-id"
    assert task.ground_truth == "002"
    assert task.metadata["prepared_example"]["extra"]["secret"] == "PRIVATE_SENTINEL"
    task.metadata.update(sample_index=2, execution_id="execution")
    public = benchmark.public_task(task)
    assert public.task_id == task.task_id
    assert public.problem == "Return two"
    assert public.ground_truth is None
    assert public.metadata == {"sample_index": 2, "execution_id": "execution"}
    public.metadata["sample_index"] = 9
    assert task.metadata["sample_index"] == 2
    monkeypatch.setattr("alphadiana.benchmarks.aime.benchmark.load_dataset_with_retry", lambda *a, **k: [row])
    assert AIMEBenchmark().load_tasks({"dataset": "fixture"})[0].task_id == "aime_diana-id"
    assert AIMEBenchmark().default_scorer() == "numeric"
    assert benchmark.default_scorer() == "integer_answer"
    assert prepared.manifest_path.is_file()


def test_aime_replay_keeps_denominators_failures_and_resume_identity(tmp_path, monkeypatch):
    from alphadiana.workflows.runner import Runner

    def forbidden_solver(*args, **kwargs):
        raise AssertionError("scoring replay must never invoke the solver")

    monkeypatch.setattr(Runner, "run", forbidden_solver)
    scorer = IntegerAnswerScorer()
    store = ResultStore(str(tmp_path), "golden", run_metadata={"scorer_name": scorer.name})
    for task_id, answer in (("correct", "205"), ("correct", "204"), ("wrong", "205"), ("unscoreable", "unknown")):
        task = BenchmarkTask(task_id, "Return an integer", "204")
        response = AgentResponse(answer)
        store.append(task, response, scorer.score(task, response))
    store.append_error(
        BenchmarkTask("failed", "Return an integer", "204"),
        error={"error_type": "runtime_error", "message": "constructed execution failure"},
    )
    manifest = {"expected_task_ids": ["correct", "wrong", "unscoreable", "failed", "missing"], "num_samples": 1}
    store.save_manifest(manifest)
    records = store.load()
    summary = compute_reliability_summary(records, manifest)
    assert len(records) == 4
    assert store.completed_sample_ids(scorer.name) == {("correct", 0), ("wrong", 0)}
    assert summary["denominators"]["observed_valid_accuracy"] == 2
    assert summary["observed_valid_accuracy"] == 0.5
    assert summary["expected_sample_accuracy"] == 0.2
    assert summary["coverage"] == 0.8
    assert summary["missing_samples"] == summary["error_records"] == 1
    original = Artifacts(store.path)
    replay = original.rescore(scorer)
    assert [(r["task_id"], r["correct"], r["score_status"]) for r in replay.records()] == [
        (r["task_id"], r["correct"], r["score_status"]) for r in records
    ]
    assert all(r["token_usage"] == {} for r in replay.records())
