import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.statistics import RunStatistics
from alphadiana.results.store import ResultStore
from alphadiana.results.status import (
    infer_score_status,
    is_legacy_timeout_zero_record,
    is_valid_completed_record,
    normalize_legacy_timeout_zero_record,
)
from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import AgentRegistry
from alphadiana.scorer.base import ScoreResult, Scorer
from alphadiana.scorer.registry import ScorerRegistry
from alphacore_cli.evaluation.single_rollout import main
from alphadiana.workflows.single_rollout import _record_payload, _select_task, run_single


def _task(task_id: str) -> BenchmarkTask:
    return BenchmarkTask(task_id=task_id, problem="p", ground_truth="g")


def test_select_task_requires_one_task_without_id():
    with pytest.raises(ValueError, match="exactly one task"):
        _select_task([_task("a"), _task("b")], None)


def test_select_task_uses_explicit_id():
    selected = _select_task([_task("a"), _task("b")], "b")
    assert selected.task_id == "b"


def test_select_task_reports_unknown_id():
    with pytest.raises(ValueError, match="was not found"):
        _select_task([_task("a")], "missing")


class _FixedAnswerAgent(Agent):
    solved: list[str] = []

    @property
    def name(self) -> str:
        return "single_rollout_fixed_answer"

    def setup(self, config: dict) -> None:
        self.answer = config["answer"]

    def solve(self, task, sandbox=None) -> AgentResponse:
        _FixedAnswerAgent.solved.append(task.task_id)
        return AgentResponse(
            answer=self.answer,
            trajectory=[{"role": "assistant", "content": self.answer}],
        )


AgentRegistry.register("single_rollout_fixed_answer", _FixedAnswerAgent)


class _EvaluatorFailureScorer(Scorer):
    @property
    def name(self) -> str:
        return "single_rollout_evaluator_failure"

    def score(self, task, response) -> ScoreResult:
        return ScoreResult(
            correct=False,
            score=-1000.0,
            expected=task.ground_truth,
            predicted=response.answer,
            metadata={"error": "official evaluator unavailable"},
        )


ScorerRegistry.register("single_rollout_evaluator_failure", _EvaluatorFailureScorer)


def _config(tmp_path, *, num_samples: int = 1):
    path = tmp_path / "task.yaml"
    path.write_text(
        f"""run_id: fixed
output_dir: {tmp_path / "results"}
num_samples: {num_samples}
agent:
  name: single_rollout_fixed_answer
  version: v1
  config:
    answer: "5"
benchmark:
  name: custom
  config:
    problems:
      - id: addition
        problem: What is 2 + 3?
        answer: "5"
scorer:
  name: exact_match
""",
        encoding="utf-8",
    )
    return path


def test_run_single_executes_every_call_in_a_fresh_run(tmp_path):
    config = _config(tmp_path)
    _FixedAnswerAgent.solved.clear()

    first = run_single(str(config))
    second = run_single(str(config), overrides=["agent.config.answer=7"])

    assert _FixedAnswerAgent.solved == ["addition", "addition"]
    assert first["run_id"] != second["run_id"]
    assert (first["status"], first["correct"]) == ("complete", True)
    assert (second["status"], second["correct"]) == ("complete", False)
    assert second["evidence"]["trajectory_available"] is True


def test_run_single_rejects_existing_run_id(tmp_path):
    config = _config(tmp_path)
    run_single(str(config), run_id="reused")

    with pytest.raises(ValueError, match="already has results"):
        run_single(str(config), run_id="reused")


def test_run_single_rejects_multiple_samples(tmp_path):
    with pytest.raises(ValueError, match="num_samples"):
        run_single(str(_config(tmp_path, num_samples=2)))


@pytest.mark.parametrize(
    ("benchmark_name", "expected_status"),
    [
        ("ale_bench", "verifier_error"),
        ("evox_problems", "verifier_error"),
        ("custom", "scorer_error"),
    ],
)
def test_evaluator_error_is_not_a_candidate_score(benchmark_name, expected_status):
    record = {
        "benchmark_name": benchmark_name,
        "score_status": "valid_scored",
        "score": -1000.0,
        "correct": False,
        "score_metadata": {"error": "official evaluator unavailable"},
    }
    assert infer_score_status(record) == expected_status


def test_candidate_compilation_error_remains_a_valid_score():
    record = {
        "benchmark_name": "ale_bench",
        "score": -1000.0,
        "correct": False,
        "score_metadata": {"judge_result": "COMPILATION_ERROR"},
    }
    assert infer_score_status(record) == "valid_scored"


def test_ale_internal_error_is_invalid_evaluation():
    record = {
        "benchmark_name": "ale_bench",
        "score_status": "valid_scored",
        "score": -1000.0,
        "correct": False,
        "score_metadata": {"judge_result": "INTERNAL_ERROR"},
    }
    assert infer_score_status(record) == "verifier_error"
    assert is_valid_completed_record(record) is False


def test_evaluator_error_is_not_normalized_to_legacy_timeout_score():
    record = {
        "benchmark_name": "evox_problems",
        "error": {"error_type": "AgentTimeoutError", "message": "timed out after 60s"},
        "score_metadata": {"error": "official evaluator unavailable"},
    }
    assert is_legacy_timeout_zero_record(record) is False
    assert infer_score_status(record) == "verifier_error"


@pytest.mark.parametrize("status", ["verifier_error", "scorer_error"])
def test_typed_evaluator_timeout_is_not_a_candidate_timeout(status):
    record = {
        "error": {"error_type": status, "message": "timed out after 60s"},
        "score": None,
        "correct": None,
    }
    assert not is_legacy_timeout_zero_record(record)
    assert infer_score_status(record) == status


@pytest.mark.parametrize("error_type", ["APITimeoutError", "ReadTimeout", "httpx.ReadTimeout"])
def test_provider_timeout_stays_unscored_on_write_resume_and_report(tmp_path, error_type):
    store = ResultStore(str(tmp_path), "provider-timeout")
    error = {"error_type": error_type, "error": "The request timed out after 30s"}
    store.append_error(_task("t"), error=error)
    path = Path(store.path)
    saved = path.read_bytes()
    raw = json.loads(saved)
    loaded = store.load()[0]
    reopened = Artifacts(path).records()[0]

    for row in (raw, loaded, reopened):
        assert row["score_status"] == "provider_error"
        assert row["score"] is None and row["correct"] is None
        assert row["error"] == error
        assert not is_valid_completed_record(row)
    assert store.completed_sample_ids() == set()
    statistics = RunStatistics.from_records([raw])
    assert statistics.valid == statistics.metric_results == []
    assert path.read_bytes() == saved


@pytest.mark.parametrize("error_type", ["APITimeoutError", "ReadTimeout", "RuntimeError"])
def test_explicit_provider_timeout_not_normalized_when_reopening_legacy_rows(error_type):
    row = {
        "score_status": "provider_error",
        "score": None,
        "correct": None,
        "error": {"error_type": error_type, "error": "request timed out"},
    }
    assert normalize_legacy_timeout_zero_record(row) == row
    assert infer_score_status(row) == "provider_error"


def test_measured_native_budget_timeout_remains_a_completed_zero(tmp_path):
    store = ResultStore(str(tmp_path), "solver-deadline")
    response = AgentResponse(
        answer=None,
        finish_reason="timeout",
        metadata={"native_harness_timeout_scored_zero": True},
    )
    store.append(_task("t"), response, ScoreResult(False, 0.0, "g", None))
    row = store.load()[0]
    assert row["score_status"] == "valid_scored"
    assert row["score"] == 0.0 and row["correct"] is False
    assert store.completed_sample_ids() == {("t", 0)}


def test_untyped_legacy_solver_timeout_keeps_existing_read_compatibility():
    row = {"error": {"error_type": "AgentTimeoutError", "error": "timed out after 30s"}}
    normalized = normalize_legacy_timeout_zero_record(row)
    assert normalized["score"] == 0.0
    assert normalized["score_metadata"]["legacy_timeout_scored_zero"] is True
    assert "score" not in row


def test_empty_exception_message_still_invalidates_score():
    record = {
        "benchmark_name": "ale_bench",
        "score": -1000.0,
        "correct": False,
        "score_metadata": {"error": ""},
    }
    assert infer_score_status(record) == "verifier_error"


@pytest.mark.parametrize(
    "score_metadata",
    [
        {"metrics": {"combined_score": 0.0, "error": 0.0}},
        {"metrics": {"error": 0.0, "timeout": True}},
        {"metrics": {"error": 0.0, "disk_space_error": True}},
        {
            "metrics": {"combined_score": 0.0},
            "artifact_keys": ["error", "status", "traceback"],
        },
        {"metrics": {"combined_score": 0.0}, "artifact_keys": ["stderr", "exit_code"]},
        {"metrics": {"combined_score": 0.0}, "artifact_keys": ["raw_output"]},
    ],
)
def test_evox_upstream_failure_signals_never_become_rewards(tmp_path, score_metadata):
    record = {
        "benchmark_name": "evox_problems",
        "score_status": "valid_scored",
        "score": -1000.0,
        "correct": False,
        "score_metadata": score_metadata,
    }
    assert infer_score_status(record) == "verifier_error"
    assert not is_valid_completed_record(record)
    config = SimpleNamespace(
        output_dir=str(tmp_path),
        run_id="run",
        agent_name="pi",
        agent_version="v1",
        benchmark_name="evox_problems",
        scorer_name="evox_problems",
    )
    runner = SimpleNamespace(
        result_store=SimpleNamespace(
            path=str(tmp_path / "run.jsonl"),
            manifest_path=tmp_path / "manifest.json",
        )
    )
    payload = _record_payload(config, runner, "failed-evaluation", record)
    assert payload["outcome_category"] == "evaluation_failure"
    assert payload["score"] is None
    assert payload["correct"] is None
    record.update(score=None, correct=None, score_status="runtime_error")
    record["error"] = {
        "error_type": "AgentTimeoutError",
        "message": "timed out after 60s",
    }
    assert not is_legacy_timeout_zero_record(record)
    assert infer_score_status(record) == "verifier_error"


@pytest.mark.parametrize(
    "score_metadata",
    [
        {"metrics": {"combined_score": 0.0}, "candidate_error": "Timeout"},
        {"metrics": {"combined_score": 0.0, "error": "Timeout"}},
        {"metrics": {"validity": 0.0, "error": "Invalid shapes"}},
        {"metrics": {"combined_score": 0.0}, "artifact_keys": ["error"]},
        {"metrics": {"combined_score": 0.0}, "artifact_keys": ["error", "status"]},
    ],
)
def test_evox_candidate_verdict_is_not_an_evaluator_failure(tmp_path, score_metadata):
    record = {
        "benchmark_name": "evox_problems",
        "score_status": "valid_scored",
        "score": 0.0,
        "correct": False,
        "score_metadata": score_metadata,
    }
    assert infer_score_status(record) == "valid_scored"
    assert is_valid_completed_record(record)
    config = SimpleNamespace(
        output_dir=str(tmp_path),
        run_id="run",
        agent_name="pi",
        agent_version="v1",
        benchmark_name="evox_problems",
        scorer_name="evox_problems",
    )
    runner = SimpleNamespace(
        result_store=SimpleNamespace(
            path=str(tmp_path / "run.jsonl"),
            manifest_path=tmp_path / "manifest.json",
        )
    )
    payload = _record_payload(config, runner, "candidate", record)
    assert payload["status"] == "complete"
    assert payload["score"] == 0.0
    assert payload["correct"] is False


def test_evox_measured_zero_without_error_remains_valid():
    assert (
        infer_score_status(
            {
                "benchmark_name": "evox_problems",
                "score": 0.0,
                "correct": True,
                "score_metadata": {
                    "metrics": {"combined_score": 0.0},
                    "artifact_keys": [],
                },
            }
        )
        == "valid_scored"
    )


@pytest.mark.parametrize(
    ("score_status", "error_type", "expected_category"),
    [
        ("provider_error", "ProviderError", "serving_failure"),
        ("runtime_error", "native_harness_container", "infrastructure_failure"),
        ("runtime_error", "native_harness_execution", "execution_failure"),
        ("verifier_error", "", "evaluation_failure"),
        ("no_answer", "", "candidate_failure"),
        ("agent_error", "AgentError", "execution_failure"),
        ("unscored", "", "unscored_failure"),
        ("preserved_failure", "", "unscored_failure"),
    ],
)
def test_single_rollout_failure_categories(
    tmp_path, score_status, error_type, expected_category
):
    config = SimpleNamespace(
        output_dir=str(tmp_path),
        run_id="run",
        agent_name="pi",
        agent_version="v1",
        benchmark_name="ale_bench",
        scorer_name="ale_bench",
    )
    store = SimpleNamespace(
        path=str(tmp_path / "run.jsonl"),
        manifest_path=tmp_path / "run" / "run_manifest.json",
    )
    runner = SimpleNamespace(result_store=store)
    record = {
        "score_status": score_status,
        "score": -1000.0,
        "correct": False,
        "error": {"error_type": error_type} if error_type else None,
    }
    payload = _record_payload(config, runner, "task", record)
    assert payload["outcome_category"] == expected_category
    assert payload["score"] is None
    assert payload["correct"] is None


def test_single_rollout_masks_evaluator_failure_score(tmp_path):
    config = _config(tmp_path)
    result = run_single(
        str(config), overrides=["scorer.name=single_rollout_evaluator_failure"]
    )
    assert result["status"] == "scorer_error"
    assert result["score_status"] == "scorer_error"
    assert result["outcome_category"] == "evaluation_failure"
    assert result["score"] is None
    assert result["correct"] is None

    with open(result["evidence"]["result_jsonl"], encoding="utf-8") as source:
        records = [json.loads(line) for line in source]
    assert len(records) == 1
    assert records[0]["score"] == -1000.0  # retained only as forensic evidence
    assert records[0]["score_status"] == "scorer_error"
    assert is_valid_completed_record(records[0]) is False

    summary = ReportGenerator().generate(
        ResultStore(str(tmp_path / "results"), result["run_id"])
    )
    assert summary.valid_scored == 0
    assert summary.failed == 1


def test_main_writes_error_result_file(tmp_path):
    output = tmp_path / "result.json"

    code = main(
        [str(_config(tmp_path)), "--task-id", "missing", "--output", str(output)]
    )

    assert code == 1
    assert json.loads(output.read_text(encoding="utf-8"))["error_type"] == "ValueError"
