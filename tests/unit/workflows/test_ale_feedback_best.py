"""Best-source continuation keeps public selection and consumed rounds separate."""

import copy
import hashlib
from dataclasses import replace

import pytest

from alphadiana.benchmarks.ale import ale_bench as ale
from alphadiana.harness.base import AgentResponse
from alphadiana.workflows.ale_feedback import ALEFeedback
from tests.unit.workflows.test_ale_feedback import protocol as protocol
from tests.unit.workflows.test_ale_feedback_resume import prefix_for


def best_config(run, **settings):
    return replace(
        run.config,
        benchmark_config={**run.config.benchmark_config, "problem_ids": ["ahc002"]},
        ale_feedback={**run.config.ale_feedback, "solution_start": "best", **settings},
    )


def initial_solution(run, score=20):
    public = copy.deepcopy(prefix_for(run)["rounds"][3]["public"])
    public["absolute_score"] = score
    return {"task_id": run.task.task_id, "source": run.sources[3], "public": public}


def test_every_round_restores_best_source_and_matching_feedback(protocol):
    run = protocol
    inputs = []

    class Agent:
        def _solve(self, task, *, retained_workspace):
            path = retained_workspace / "solution.cpp"
            inputs.append(path.read_text() if path.exists() else None)
            number = len(inputs)
            if number > 1:
                previous = 1 if number == 2 else 2
                assert f"fixture-round-{previous}" in task.problem
                assert "private-case-marker" not in task.problem
            path.write_bytes(run.sources[number - 1].encode())
            return AgentResponse(
                answer="",
                finish_reason="completed",
                token_usage={"completion_tokens": 1},
            )

    feedback = ALEFeedback(best_config(run))
    response = feedback.solve(
        Agent(), run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    assert inputs == [
        None,
        *[
            s.replace("\r\n", "\n")
            for s in [run.sources[0], run.sources[1], run.sources[1], run.sources[1]]
        ],
    ]
    assert run.public_calls == run.sources
    assert response.answer == run.sources[1]
    assert response.metadata["ale_feedback"]["selected_round"] == 2
    assert response.token_usage["completion_tokens"] == 5


@pytest.mark.parametrize("direction", ["maximize", "minimize"])
def test_inherited_best_is_context_not_a_free_new_solve_or_private_selection(
    protocol, direction
):
    run = protocol
    run.task.metadata["score_type"] = direction
    if direction == "minimize":
        run.scores = [9, 1, 1, 5, 3]
    initial = initial_solution(run, 20 if direction == "maximize" else 0.5)
    initial["public"]["score_type"] = direction
    calls = []

    class Agent:
        def _solve(self, task, *, retained_workspace):
            path = retained_workspace / "solution.cpp"
            assert path.read_bytes() == initial["source"].encode()
            assert "fixture-round-4" in task.problem
            assert "private-case-marker" not in task.problem
            calls.append(task)
            path.write_bytes(run.sources[len(calls) - 1].encode())
            return AgentResponse(
                answer="", finish_reason="stop", token_usage={"completion_tokens": 1}
            )

    feedback = ALEFeedback(best_config(run, initial_solution=initial))
    response = feedback.solve(
        Agent(), run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    report = response.metadata["ale_feedback"]
    assert len(calls) == len(report["rounds"]) == 5
    assert (
        report["initial_source_sha256"]
        == hashlib.sha256(initial["source"].encode()).hexdigest()
    )
    assert report["selected_round"] == 2 and response.answer == run.sources[1]
    assert run.public_calls == run.sources and run.private_calls == []
    scorer = ale.ALEBenchScorer()
    scorer.setup(run.config.scorer_config)
    feedback.score_final(scorer, run.task, response)
    assert run.private_calls == [run.sources[1]]


def test_best_resume_uses_best_prefix_source_not_last_source(protocol):
    run = protocol
    prefix = prefix_for(run)
    calls = []

    class Agent:
        def _solve(self, task, *, retained_workspace):
            path = retained_workspace / "solution.cpp"
            assert path.read_bytes() == run.sources[1].encode()
            assert (
                "fixture-round-2" in task.problem
                and "fixture-round-4" not in task.problem
            )
            calls.append(task)
            path.write_bytes(run.sources[4].encode())
            return AgentResponse(
                answer="", finish_reason="stop", token_usage={"completion_tokens": 50}
            )

    feedback = ALEFeedback(best_config(run, resume_prefix=prefix))
    response = feedback.solve(
        Agent(), run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    assert len(calls) == 1 and run.public_calls == [run.sources[4]]
    assert response.metadata["ale_feedback"]["rounds"][:4] == prefix["rounds"]
    assert response.metadata["ale_feedback"]["selected_round"] == 2


@pytest.mark.parametrize(
    "bad", ["private", "source", "task", "cases", "ineligible", "original"]
)
def test_invalid_initial_evidence_is_refused_before_solver_dispatch(protocol, bad):
    initial = initial_solution(protocol)
    if bad == "private":
        initial["public"]["evaluation_mode"] = "private"
    elif bad == "source":
        initial["source"] += "// changed"
    elif bad == "task":
        initial["task_id"] = "ale_bench_other"
    elif bad == "cases":
        initial["public"]["case_results"].pop()
    elif bad == "ineligible":
        initial["public"]["judge_result"] = "WRONG_ANSWER"
        for item in initial["public"]["case_results"]:
            item["verdict"] = "WRONG_ANSWER"
    config = best_config(protocol, initial_solution=initial)
    if bad == "original":
        config = replace(
            config, ale_feedback={**config.ale_feedback, "solution_start": "original"}
        )
    with pytest.raises(ValueError):
        ALEFeedback(config)
    assert protocol.public_calls == protocol.private_calls == []
