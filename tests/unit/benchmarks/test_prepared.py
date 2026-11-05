"""Prepared-data scoring keeps private policy bindings and replay semantics."""

import json

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.prepared import PreparedBenchmark
from alphadiana.data_preprocess.prepare_custom_data import prepare
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import AgentResponse
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore
from alphadiana.scorer.prepared import PreparedAnswerScorer


def dataset(tmp_path, grader_id, answer):
    source = tmp_path / "source.jsonl"
    source.write_text(json.dumps({"id": "one", "question": "Public question", "answer": answer, "secret": "PRIVATE_SENTINEL"}) + "\n")
    prepare(data_source=str(source), dataset_name="prepared_fixture", question_key="question",
            answer_key="answer", id_key="id", metadata_keys=("secret",), grader_id=grader_id,
            output_root=tmp_path / "data", output_format="jsonl")
    return {"dataset_name": "prepared_fixture", "root": tmp_path / "data"}


@pytest.mark.parametrize("grader_id,gold,answer,protocol", [
    ("exact_match", "red", "Final answer: red", "apollo.exact_match.v1"),
    ("integer_answer", "002", r"\boxed{2}", "apollo.integer_answer.v1"),
    ("math_expression", "x**2+2*x+1", r"\boxed{(x+1)**2}", "apollo.math_expression.v2"),
])
def test_prepared_formal_policies_are_scoreable_and_replay_without_solver(tmp_path, grader_id, gold, answer, protocol, monkeypatch):
    benchmark = PreparedBenchmark()
    task = benchmark.load_tasks(dataset(tmp_path, grader_id, gold))[0]
    scorer = PreparedAnswerScorer()
    scorer.setup({})
    result = scorer.score(task, AgentResponse(answer))
    assert result.correct is True
    assert result.metadata == {"grader_id": grader_id, "protocol": protocol, "verdict": True}
    public = benchmark.public_task(task)
    assert public.task_id == task.task_id and public.problem == "Public question"
    assert public.ground_truth is None and public.metadata == {}
    assert "PRIVATE_SENTINEL" in str(task.metadata)
    assert "PRIVATE_SENTINEL" not in str(public)
    store = ResultStore(str(tmp_path / "results"), "prepared", run_metadata={"scorer_name": scorer.name})
    store.append(task, AgentResponse(answer), result)
    monkeypatch.setattr(Runner, "run", lambda _: pytest.fail("replay must not invoke a solver"))
    replay = Artifacts(store.path).rescore(scorer)
    assert replay.records()[0]["score_metadata"]["protocol"] == protocol
    assert replay.records()[0]["correct"] is True


def test_environment_predicate_is_rejected_before_agent_setup(tmp_path, monkeypatch):
    settings = dataset(tmp_path, "environment_success", "environment")
    config = ExperimentConfig(agent_name="direct_llm", agent_version="test", benchmark_name="prepared",
                              scorer_name="prepared_answer", benchmark_config=settings,
                              output_dir=str(tmp_path / "results"), run_id="rejected")
    from alphadiana.harness.direct_llm.agent import DirectLLMAgent
    monkeypatch.setattr(DirectLLMAgent, "setup", lambda *_: pytest.fail("unsupported grader must fail before agent setup"))
    with pytest.raises(ValueError, match="execution backend"):
        Runner(config).setup()
    with pytest.raises(ValueError, match="execution backend"):
        PreparedAnswerScorer().setup({"grader_id": "environment_success"})


def test_replay_refuses_changed_protocol_and_conflicting_policy():
    task = BenchmarkTask("one", "question", "1", {"grader_id": "math_expression", "grader_protocol": "apollo.math_expression.v1"})
    scorer = PreparedAnswerScorer()
    with pytest.raises(ValueError, match="protocol changed"):
        scorer.validate_task(task)
    scorer.setup({"grader_id": "integer_answer"})
    with pytest.raises(ValueError, match="conflicts"):
        scorer.validate_task(task)


def test_unscoreable_answer_remains_none():
    scorer = PreparedAnswerScorer()
    scorer.setup({"grader_id": "integer_answer"})
    result = scorer.score(BenchmarkTask("one", "question", "2"), AgentResponse("unknown"))
    assert result.correct is None and result.score is None


def test_public_input_field_must_be_explicit_and_nonempty(tmp_path):
    settings = dataset(tmp_path, "exact_match", "red")
    with pytest.raises(ValueError, match="statement or prompt"):
        PreparedBenchmark().load_tasks({**settings, "input_field": "answer"})
