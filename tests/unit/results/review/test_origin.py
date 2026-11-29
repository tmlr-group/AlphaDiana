"""Curated prepared tasks retain grading ownership and required environments."""

import json
import shutil

import pytest

from alphadiana.benchmarks.prepared import PreparedBenchmark
from alphadiana.benchmarks.review_cases import ReviewCasesBenchmark
from alphadiana.data_preprocess.prepare_custom_data import prepare
from alphadiana.harness.base import AgentResponse
from alphadiana.results.review import ReviewWorkspace
from alphadiana.results.review.evidence import rows
from alphadiana.results.store import ResultStore
from alphadiana.scorer.prepared import PreparedAnswerScorer
from alphadiana.services.research.experiments import ExperimentWorkspace
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner


def source_case(tmp_path, *, environment=None):
    source = tmp_path / "source.jsonl"
    source.write_text(
        json.dumps(
            {
                "id": "one",
                "question": "Public question",
                "answer": "red",
                "secret": "PRIVATE-PREPARED-SENTINEL",
            }
        )
        + "\n"
    )
    prepare(
        data_source=str(source),
        dataset_name="prepared_fixture",
        question_key="question",
        answer_key="answer",
        id_key="id",
        metadata_keys=("secret",),
        grader_id="exact_match",
        output_root=tmp_path / "data",
        output_format="jsonl",
    )
    settings = {"dataset_name": "prepared_fixture", "root": str(tmp_path / "data")}
    task = PreparedBenchmark().load_tasks(settings)[0]
    scorer = PreparedAnswerScorer()
    scorer.setup({})
    store = ResultStore(
        str(tmp_path / "results"), "saved", run_metadata={"scorer_name": scorer.name}
    )
    response = AgentResponse(
        answer="Final answer: blue", raw_output="Final answer: blue"
    )
    store.append(task, response, scorer.score(task, response))
    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="fixture",
        benchmark_name="prepared",
        benchmark_config=settings,
        scorer_name="prepared_answer",
        sandbox_name="fixture" if environment is not None else None,
        sandbox_config=environment or {},
    )
    contract = Runner(config)._task_contract()
    store.save_manifest({"benchmark_name": "prepared", "task_contract": contract})
    root = tmp_path / "results"
    ref = rows(root, "saved")[1][0][0]
    review = ReviewWorkspace(root)
    case = review.create_case(
        name="Curated prepared failure", source=ref, request_id="case"
    )
    freeze = review.freeze(
        name="Prepared subset",
        members=[{"id": case["id"], "version": case["version"]}],
        request_id="freeze",
    )
    return root, review, case, freeze, task, contract


def test_prepared_source_binding_survives_dataset_expiry_without_gold_leak(tmp_path):
    root, review, case, freeze, original_task, _ = source_case(tmp_path)
    assert case["task_origin"]["prepared"]["task_uid"] == original_task.task_id
    assert case["task_origin"]["prepared"]["ownership"] == "canonical_prepared_dataset"
    assert "PRIVATE-PREPARED-SENTINEL" not in json.dumps(review.frozen(freeze["id"]))
    source_bytes = (root / "saved.jsonl").read_bytes()
    shutil.rmtree(tmp_path / "data")
    config = {"results_dir": str(root), "freeze_id": freeze["id"]}
    benchmark = ReviewCasesBenchmark()
    task = benchmark.load_tasks(config)[0]
    assert task.metadata["prepared_example"]["task_uid"] == original_task.task_id
    assert task.metadata["grader_protocol"] == original_task.metadata["grader_protocol"]
    public = benchmark.public_task(task)
    assert public.ground_truth is None and public.metadata == {}
    assert "PRIVATE-PREPARED-SENTINEL" not in str(public)
    scorer = PreparedAnswerScorer()
    scorer.setup({})
    assert scorer.score(task, AgentResponse(answer="Final answer: red")).correct is True
    changed = review.revise_case(
        case_id=case["id"],
        expected_version=1,
        name="New task",
        problem="Changed public input",
        archived=False,
        request_id="derive",
    )
    assert changed["task_origin"]["relationship"] == "derived_case"
    assert review.frozen(freeze["id"])["cases"][0]["problem"] == "Public question"
    assert (root / "saved.jsonl").read_bytes() == source_bytes


def test_environment_binding_rejects_changed_or_unsupported_consumer_before_dispatch(
    tmp_path,
):
    root, _review, _case, freeze, _task, _contract = source_case(
        tmp_path, environment={"image": "sha256:" + "a" * 64}
    )

    def config(**options):
        return ExperimentConfig(
            agent_name="direct_llm",
            agent_version="fixture",
            benchmark_name="review_cases",
            benchmark_config={"results_dir": str(root), "freeze_id": freeze["id"]},
            scorer_name="prepared_answer",
            **options,
        )

    assert (
        ReviewCasesBenchmark.validate_experiment_config(
            config(
                sandbox_name="fixture", sandbox_config={"image": "sha256:" + "a" * 64}
            )
        )
        == []
    )
    assert (
        "frozen task environment"
        in ReviewCasesBenchmark.validate_experiment_config(config())[0]
    )
    with pytest.raises(ValueError, match="environment"):
        ExperimentWorkspace(root).prepare_experiment(
            name="Unsupported text consumer",
            freeze_id=freeze["id"],
            variants=[{}],
            limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 10},
            request_id="rejected",
        )


def test_redacted_environment_never_becomes_a_runnable_recipe(tmp_path):
    root, _review, case, freeze, _task, contract = source_case(
        tmp_path, environment={"api_key": "PRIVATE-ENV-SECRET"}
    )
    assert "PRIVATE-ENV-SECRET" not in json.dumps(contract)
    assert case["task_origin"]["environment"]["configuration_state"] == "redacted"
    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="fixture",
        benchmark_name="review_cases",
        benchmark_config={"results_dir": str(root), "freeze_id": freeze["id"]},
        scorer_name="prepared_answer",
    )
    assert (
        "requires admitted configuration"
        in ReviewCasesBenchmark.validate_experiment_config(config)[0]
    )
