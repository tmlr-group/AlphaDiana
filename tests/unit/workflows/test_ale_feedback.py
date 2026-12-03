"""The Diana ALE feedback protocol using synthetic judge and Pi bridge responses."""

import hashlib
import json
import os
import threading
from dataclasses import replace
from pathlib import Path
from subprocess import TimeoutExpired
from types import SimpleNamespace

import pytest
from alphacore.execution.container_runtime.podman_cli import PodmanError, PodmanResult

from alphadiana.benchmarks.ale import ale_bench as ale
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native import invocation
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent
from alphadiana.harness.pi.agent import PiAgent
from alphadiana.workflows.ale_feedback import ALEFeedback
from alphadiana.workflows.config.experiment_config import ExperimentConfig


def make_config(tmp_path):
    return ExperimentConfig(
        agent_name="pi",
        agent_version="fixture",
        agent_config={
            "image": "sha256:" + "a" * 64,
            "model": "fixture",
            "api_base": "http://model.invalid/v1",
        },
        benchmark_name="ale_bench",
        benchmark_config={"lite_version": False},
        scorer_name="ale_bench",
        scorer_config={"evaluation_mode": "private", "record_case_results": True},
        output_dir=str(tmp_path),
        task_retries=0,
        ale_feedback={"rounds": 5, "parallel_judges": 2},
    )


@pytest.fixture
def protocol(monkeypatch, tmp_path, request):
    harness = getattr(request, "param", "pi")
    lite = harness == "deepseek_harness"
    public_seeds = list(range(50))
    private_seeds = [200, 201, 202]
    sources = [
        f"\r\n // Program number {index}\r\nint main() {{}}\r\n"
        for index in range(1, 6)
    ]
    state = SimpleNamespace(
        public_calls=[],
        private_calls=[],
        bridge_requests=[],
        containers=[],
        closed_sessions=0,
        sources=sources,
        scores=[1, 9, 9, 5, 3],
        faulty_round=None,
        public_errors=0,
        private_errors=0,
        bridge_finish="completed",
        bridge_answer="",
        attachment_timeout=False,
        workspace_writer=None,
        cancel_after_first=None,
    )

    class Session:
        def __init__(self, **settings):
            assert settings["problem_id"] == "ahc002"
            self.lite = settings["lite_version"]
            assert self.lite is False or lite
            self.public_seeds = public_seeds[:5] if self.lite else public_seeds
            self._private_seeds = private_seeds

        def public_eval(self, source, **options):
            assert self.lite is False
            state.public_calls.append(source)
            assert options["code_language"] == "cpp20"
            index = sources.index(source)
            result = self.result(50, state.scores[index], f"fixture-round-{index + 1}")
            if (
                len(state.public_calls) <= state.public_errors
                or state.faulty_round == index + 1
            ):
                result.case_results[0].judge_result.value = "INTERNAL_ERROR"
            return result

        def private_eval(self, source, **options):
            assert self.lite is lite
            state.private_calls.append(source)
            assert options["judge_version"] == "202301"
            result = self.result(3, 100, "private-case-marker")
            if len(state.private_calls) <= state.private_errors:
                result.overall_judge_result.value = "INTERNAL_ERROR"
            return result, 10, 1234

        @staticmethod
        def result(count, score, feedback):
            return SimpleNamespace(
                overall_judge_result=SimpleNamespace(value="ACCEPTED"),
                overall_absolute_score=score,
                overall_relative_score=0,
                allow_score_non_ac=False,
                case_results=[
                    SimpleNamespace(
                        judge_result=SimpleNamespace(value="ACCEPTED"),
                        absolute_score=1,
                        message=feedback,
                    )
                    for _ in range(count)
                ],
            )

        def close(self):
            state.closed_sessions += 1

    class Podman:
        def rootless(self):
            return True

        def image_exists(self, _image):
            return True

        def host_loopback_network(self, *, timeout=None):
            return "slirp4netns:allow_host_loopback=true"

        def create(self, _image, **options):
            state.containers.append(options)

        def start_attached(self, name, *, input_text, timeout=None):
            options = state.containers[-1]
            assert options["name"] == name
            state.bridge_requests.append(json.loads(input_text))
            round_index = len(state.bridge_requests) - 1
            work = Path(
                next(
                    mount for mount in options["volumes"] if mount.endswith(":/work:rw")
                )[:-9]
            )
            public = Path(
                next(
                    mount
                    for mount in options["volumes"]
                    if mount.endswith(":/input:ro")
                )[:-10]
            )
            assert (public / "attachments" / "statement.txt").exists() == (
                round_index == 0
            )
            if round_index > 0 and sources[round_index - 1] is not None:
                assert (work / "solution.cpp").read_bytes() == sources[
                    round_index - 1
                ].encode()
            source = sources[round_index]
            if state.workspace_writer is not None:
                state.workspace_writer(work)
            elif source is not None:
                (work / "solution.cpp").write_bytes(source.encode())
            if state.attachment_timeout:
                command = ("podman", "start", "--attach", name)
                expired = TimeoutExpired(command, timeout)
                raise PodmanError(PodmanResult(command, 124, "", "")) from expired
            if round_index == 0 and state.cancel_after_first is not None:
                state.cancel_after_first.set()
            return SimpleNamespace(
                stdout=json.dumps(
                    {
                        "answer": state.bridge_answer,
                        "finish_reason": state.bridge_finish,
                        "response_json": {"session_id": f"fresh-session-{round_index}"},
                        "token_usage": {"completion_tokens": round_index + 1},
                    }
                ),
            )

        def stop(self, *_args, **_kwargs):
            pass

        def rm(self, *_args, **_kwargs):
            pass

    monkeypatch.setattr(
        ale, "_require_ale_bench", lambda: (SimpleNamespace(start=Session), None)
    )
    monkeypatch.setattr(ale, "_package_version", lambda: "fixture")
    monkeypatch.setattr(invocation, "PodmanCLI", Podman)
    config = make_config(tmp_path)
    config = replace(
        config,
        agent_name=harness,
        benchmark_config={"lite_version": lite, "public_seed_set": "full"},
    )
    agent = DeepSeekHarnessAgent() if lite else PiAgent()
    agent.setup(config.agent_config)
    state.config = config
    state.agent = agent
    state.task = BenchmarkTask(
        "ale_bench_ahc002",
        "Public statement.\n\nReturn a complete contest submission as a single fenced code block. "
        "The time limit is 2 seconds and the memory limit is 1073741824 bytes.",
        "protected-answer-marker",
        metadata={
            "problem_id": "ahc002",
            **(
                {
                    "public_seed_set": "full",
                    "lite_public_seeds_digest": ale._digest_values(public_seeds[:5]),
                    "full_private_seeds_digest": ale._digest_values(private_seeds),
                }
                if lite
                else {}
            ),
            "lite_version": lite,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "maximize",
            "public_seed_count": 50,
            "public_seeds_digest": ale._digest_values(public_seeds),
            "private_seeds_digest": ale._digest_values(private_seeds),
        },
        attachments={"statement.txt": b"public attachment"},
    )
    yield state
    agent.teardown()


@pytest.mark.parametrize("protocol", ["pi", "deepseek_harness"], indirect=True)
@pytest.mark.parametrize("direction", ["maximize", "minimize"])
def test_rounds_share_workspace_and_privately_judge_first_best_once(
    protocol, direction
):
    run = protocol
    run.task.metadata["score_type"] = direction
    if direction == "minimize":
        run.scores = [9, 1, 1, 5, 3]
    feedback = ALEFeedback(run.config)
    response = feedback.solve(
        run.agent, run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    report = response.metadata["ale_feedback"]
    assert report["selected_round"] == 2
    assert run.public_calls == run.sources
    assert run.private_calls == []
    assert response.answer == run.sources[1]
    assert response.workspace_file_contents["solution.cpp"] == run.sources[1]
    assert response.token_usage == {"completion_tokens": 15}
    assert all(
        "The time limit is 2 seconds and the memory limit is 1073741824 bytes."
        in request["problem"]
        and "single fenced code block" not in request["problem"]
        for request in run.bridge_requests
    )
    assert [entry["source_sha256"] for entry in report["rounds"]] == [
        hashlib.sha256(source.encode()).hexdigest() for source in run.sources
    ]
    assert [entry["native"]["session_id"] for entry in report["rounds"]] == [
        f"fresh-session-{index}" for index in range(5)
    ]
    assert len({options["name"] for options in run.containers}) == 5
    mounts = {
        mount
        for options in run.containers
        for mount in options["volumes"]
        if mount.endswith(":/work:rw")
    }
    assert len(mounts) == 1
    assert not Path(next(iter(mounts))[:-9]).exists()
    assert all(len(entry["public"]["case_results"]) == 50 for entry in report["rounds"])
    for index, request in enumerate(run.bridge_requests):
        encoded = json.dumps(request)
        assert (
            "protected-answer-marker" not in encoded
            and "private_seeds_digest" not in encoded
        )
        assert "Public statement." in request["problem"]
        assert "single fenced code block" not in request["problem"]
        assert [
            round_no
            for round_no in range(1, 6)
            if f"fixture-round-{round_no}" in encoded
        ] == ([index] if index else [])

    final = ale.ALEBenchScorer()
    final.setup(run.config.scorer_config)
    result = feedback.score_final(final, run.task, response)
    assert result.expected == "protected-answer-marker"
    assert result.metadata["performance"] == 1234
    assert run.private_calls == [run.sources[1]]
    assert run.closed_sessions == 6


def test_no_candidate_has_no_public_or_private_eval(protocol):
    run = protocol
    run.sources[:] = [None] * 5
    feedback = ALEFeedback(run.config)
    response = feedback.solve(
        run.agent, run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    final = ale.ALEBenchScorer()
    final.setup(run.config.scorer_config)
    result = feedback.score_final(final, run.task, response)
    assert response.answer is None
    assert len(run.bridge_requests) == 5
    assert all(
        entry["outcome"] == "no_submission"
        for entry in response.metadata["ale_feedback"]["rounds"]
    )
    assert (
        "previous round produced no solution.cpp" in run.bridge_requests[1]["problem"]
    )
    assert result.correct is False
    assert run.public_calls == run.private_calls == []


def test_opencode_best_continues_from_exact_public_source(protocol):
    run = protocol
    run.sources[:] = [source.strip() for source in run.sources]
    config = replace(
        run.config,
        agent_name="opencode",
        agent_version="2.4.1",
        agent_config={
            "opencode_version": "2.4.1",
            "fresh_session": True,
            "persistent_memory": False,
            "memory_enabled": False,
            "model": "fixture",
            "api_base": "http://model.invalid/v1",
        },
        scorer_config={
            "evaluation_mode": "private",
            "record_case_results": True,
            "submission_source": "response",
        },
        ale_feedback={
            **run.config.ale_feedback,
            "solution_start": "best",
        },
    )
    prompts = []

    class Agent:
        name = "opencode"

        def solve(self, task):
            prompts.append(task.problem)
            index = len(prompts) - 1
            raw = (
                "Exploratory fragment:\n"
                "```cpp\nint incomplete = 0;\n```\n"
                f"Final program:\n```cpp\n{run.sources[index]}\n```"
            )
            return AgentResponse(
                answer=raw,
                raw_output=raw,
                finish_reason="",
                token_usage={"completion_tokens": index + 1},
                wall_time_sec=1,
                response_json={"session_id": f"fresh-session-{index}"},
            )

    feedback = ALEFeedback(config)
    response = feedback.solve(
        Agent(), run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    assert response.answer == run.sources[1]
    assert response.metadata["ale_feedback"]["selected_round"] == 2
    assert run.public_calls == run.sources
    assert "Previous complete solution.cpp:" not in prompts[0]
    assert run.sources[0] in prompts[1]
    assert "fixture-round-1" in prompts[1]
    assert run.sources[1] in prompts[2]
    assert run.sources[2] not in prompts[2]
    assert "fixture-round-2" in prompts[2]
    assert run.sources[1] in prompts[3]
    assert run.sources[2] not in prompts[3]
    assert "fixture-round-2" in prompts[3]
    assert "protected-answer-marker" not in "\n".join(prompts)
    assert "private_seeds_digest" not in "\n".join(prompts)

    final = ale.ALEBenchScorer()
    final.setup(config.scorer_config)
    result = feedback.score_final(final, run.task, response)
    assert run.private_calls == [run.sources[1]]
    assert result.metadata["submission_source"] == "response"
    assert (
        result.metadata["source_sha256"]
        == hashlib.sha256(run.sources[1].encode()).hexdigest()
    )


def test_opencode_no_submission_does_not_replace_public_best(protocol):
    run = protocol
    run.sources[:] = [source.strip() for source in run.sources]
    run.sources[2] = None
    run.scores[:] = [9, 3, 0, 1, 2]
    config = replace(
        run.config,
        agent_name="opencode",
        agent_version="2.4.1",
        agent_config={
            "opencode_version": "2.4.1",
            "fresh_session": True,
            "persistent_memory": False,
            "memory_enabled": False,
        },
        scorer_config={
            "evaluation_mode": "private",
            "record_case_results": True,
            "submission_source": "response",
        },
        ale_feedback={
            **run.config.ale_feedback,
            "solution_start": "best",
        },
    )
    prompts = []

    class Agent:
        name = "opencode"

        def solve(self, task):
            prompts.append(task.problem)
            index = len(prompts) - 1
            source = run.sources[index]
            if source is None:
                return AgentResponse(answer=None, raw_output="", finish_reason="")
            raw = f"```cpp\n{source}\n```"
            return AgentResponse(
                answer=raw,
                raw_output=raw,
                finish_reason="completed",
            )

    feedback = ALEFeedback(config)
    response = feedback.solve(
        Agent(), run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    assert response.answer == run.sources[0]
    assert response.metadata["ale_feedback"]["selected_round"] == 1
    assert run.public_calls == [
        run.sources[0],
        run.sources[1],
        run.sources[3],
        run.sources[4],
    ]
    assert run.sources[0] in prompts[3]
    assert run.sources[1] not in prompts[3]
    assert "fixture-round-1" in prompts[3]


@pytest.mark.parametrize(
    "agent_change,scorer_change,error",
    [
        ({"opencode_version": "latest"}, {}, "version 2.4.1"),
        ({"fresh_session": False}, {}, "fresh_session=true"),
        ({"memory_enabled": True}, {}, "no cross-round solver memory"),
        (
            {"persistent_memory": True},
            {},
            "no cross-round solver memory",
        ),
        ({}, {"submission_source": "workspace"}, "submission_source=response"),
    ],
)
def test_opencode_ale_feedback_rejects_unfrozen_runtime(
    protocol,
    agent_change,
    scorer_change,
    error,
):
    config = replace(
        protocol.config,
        agent_name="opencode",
        agent_version="2.4.1",
        agent_config={
            "opencode_version": "2.4.1",
            "fresh_session": True,
            "persistent_memory": False,
            "memory_enabled": False,
            **agent_change,
        },
        scorer_config={
            "evaluation_mode": "private",
            "record_case_results": True,
            "submission_source": "response",
            **scorer_change,
        },
    )
    with pytest.raises(ValueError, match=error):
        ALEFeedback(config)


def test_infrastructure_error_keeps_partial_source_and_stops_rounds(
    protocol, monkeypatch
):
    waits = []
    monkeypatch.setattr("alphadiana.workflows.ale_feedback.time.sleep", waits.append)
    run = protocol
    run.faulty_round = 2
    feedback = ALEFeedback(run.config)
    with pytest.raises(ale.ALEBenchEvaluationError, match="INTERNAL_ERROR") as raised:
        feedback.solve(
            run.agent, run.task, ale.ALEBenchBenchmark().public_task(run.task)
        )
    partial = raised.value.partial_response
    assert len(run.bridge_requests) == 2
    assert waits == [1, 5, 10]
    assert run.public_calls == run.sources[:1] + [run.sources[1]] * 4
    assert run.private_calls == []
    assert partial.workspace_file_contents == {
        "round-1/solution.cpp": run.sources[0],
        "round-2/solution.cpp": run.sources[1],
    }
    assert "selected_round" not in partial.metadata["ale_feedback"]
    assert run.closed_sessions == 5


@pytest.mark.parametrize("private_errors", [2, 4])
def test_retry_public_and_private_judges_without_restarting_pi(
    protocol, monkeypatch, private_errors
):
    run = protocol
    run.public_errors = 3
    run.private_errors = private_errors
    waits = []
    monkeypatch.setattr("alphadiana.workflows.ale_feedback.time.sleep", waits.append)
    feedback = ALEFeedback(run.config)
    response = feedback.solve(
        run.agent, run.task, ale.ALEBenchBenchmark().public_task(run.task)
    )
    report = response.metadata["ale_feedback"]
    assert waits == [1, 5, 10]
    assert len(run.bridge_requests) == 5
    assert run.public_calls == [run.sources[0]] * 3 + run.sources
    assert report["selected_round"] == 2
    assert "public_attempts" not in report["rounds"][0]
    assert [a["judge_result"] for a in report["public_attempts"]["1"]] == [
        "INTERNAL_ERROR",
        "INTERNAL_ERROR",
        "INTERNAL_ERROR",
        "ACCEPTED",
    ]
    scorer = ale.ALEBenchScorer()
    scorer.setup(run.config.scorer_config)
    waits.clear()
    if private_errors == 4:
        with pytest.raises(ale.ALEBenchEvaluationError) as raised:
            feedback.score_final(scorer, run.task, response)
        assert raised.value.partial_response is response
        assert report["judge_error"]["evaluation_mode"] == "private"
        assert waits == [1, 5, 10]
    else:
        assert (
            feedback.score_final(scorer, run.task, response).metadata["performance"]
            == 1234
        )
        assert waits == [1, 5]
    assert len(run.bridge_requests) == 5
    assert report["selected_round"] == 2
    assert len(report["private_attempts"]) == len(waits) + 1
    assert run.private_calls == [run.sources[1]] * (len(waits) + 1)


def test_ordinary_verdict_and_transport_error_are_not_retried(protocol, monkeypatch):
    feedback = ALEFeedback(protocol.config)

    def unexpected_delay(_seconds):
        pytest.fail("unexpected retry")

    monkeypatch.setattr(
        "alphadiana.workflows.ale_feedback.time.sleep", unexpected_delay
    )
    result = SimpleNamespace(metadata={"judge_result": "TIME_LIMIT_EXCEEDED"})
    for verdict in ("TIME_LIMIT_EXCEEDED", "WRONG_ANSWER", "COMPILATION_ERROR"):
        result.metadata["judge_result"] = verdict
        assert (
            feedback._judge(
                lambda *_: result,
                protocol.task,
                "src",
                split="public",
                attempts=[],
                cancel_event=None,
            )
            is result
        )

    def transport_error(*_):
        raise ale.ALEBenchEvaluationError("connection lost")

    with pytest.raises(ale.ALEBenchEvaluationError, match="connection lost"):
        feedback._judge(
            transport_error,
            protocol.task,
            "src",
            split="private",
            attempts=[],
            cancel_event=None,
        )


def test_cancel_during_retry_skips_next_judge(protocol, monkeypatch):
    run = protocol
    run.public_errors = 1
    cancel = threading.Event()
    waits = []

    def cancel_in_wait(seconds):
        waits.append(seconds)
        cancel.set()
        return True

    monkeypatch.setattr(cancel, "wait", cancel_in_wait)
    feedback = ALEFeedback(run.config)
    with pytest.raises(RuntimeError, match="cancelled during public retry"):
        feedback.solve(
            run.agent,
            run.task,
            ale.ALEBenchBenchmark().public_task(run.task),
            cancel_event=cancel,
        )
    assert waits == [1]
    assert run.public_calls == run.sources[:1]
    assert len(run.bridge_requests) == 1


def test_cancellation_between_rounds_starts_no_additional_episode(protocol):
    run = protocol
    cancel = threading.Event()
    run.cancel_after_first = cancel
    feedback = ALEFeedback(run.config)
    with pytest.raises(RuntimeError, match="cancel") as raised:
        feedback.solve(
            run.agent,
            run.task,
            ale.ALEBenchBenchmark().public_task(run.task),
            cancel_event=cancel,
        )
    assert len(run.bridge_requests) == 1
    assert len(run.public_calls) <= 1
    assert run.private_calls == []
    rounds = raised.value.partial_response.metadata["ale_feedback"]["rounds"]
    assert len(rounds) <= 1


def test_failed_native_round_does_not_judge_its_workspace(protocol):
    run = protocol
    run.bridge_finish = "error"
    feedback = ALEFeedback(run.config)
    with pytest.raises(invocation.NativeHarnessError, match="protocol"):
        feedback.solve(
            run.agent, run.task, ale.ALEBenchBenchmark().public_task(run.task)
        )
    assert len(run.bridge_requests) == 1
    assert run.public_calls == run.private_calls == []


def test_runner_persists_only_the_selected_final_judgment(protocol, monkeypatch):
    from alphadiana.workflows.runner import Runner

    run = protocol
    monkeypatch.setattr(
        ale.ALEBenchBenchmark, "load_tasks", lambda self, config: [run.task]
    )
    runner = Runner(run.config)
    try:
        runner.setup()
        runner.run()
        rows = runner.result_store.load()
    finally:
        runner.teardown()

    assert len(rows) == 1
    assert rows[0]["score"] == 1234
    assert len(run.public_calls) == 5
    assert run.private_calls == [run.sources[1]]


@pytest.mark.parametrize("failing_round", [None, 3])
def test_runner_publishes_round_before_solver_and_judge(
    protocol, monkeypatch, failing_round
):
    from alphadiana.workflows.runner import Runner

    run = protocol
    run.faulty_round = failing_round
    monkeypatch.setattr(
        ale.ALEBenchBenchmark, "load_tasks", lambda self, config: [run.task]
    )
    runner = Runner(run.config)
    observed = []
    monkeypatch.setattr(
        "alphadiana.workflows.ale_feedback.time.sleep", lambda _delay: None
    )

    def current_status():
        root = Path(runner.config.output_dir) / runner.config.run_id
        path = root / "status" / "ale_feedback" / f"{run.task.task_id}.sample_0.json"
        status = json.loads(path.read_text())
        assert status["task_id"] == run.task.task_id
        assert status["run_id"] == runner.config.run_id
        assert status["sample_index"] == 0
        assert status["attempt_id"] and status["execution_id"]
        return status

    solve = PiAgent._solve
    score_source = ale.ALEBenchScorer.score_source

    def checked_solve(agent, task, **kwargs):
        status = current_status()
        number = len(run.bridge_requests) + 1
        assert status["phase"] == "solver"
        assert status["current_round"] == number
        assert status["completed_rounds"] == number - 1
        assert status["completed_public_rounds"] == number - 1
        observed.append(status)
        return solve(agent, task, **kwargs)

    def checked_score(scorer, task, source):
        status = current_status()
        assert status["phase"] == scorer._evaluation_mode
        return score_source(scorer, task, source)

    monkeypatch.setattr(PiAgent, "_solve", checked_solve)
    monkeypatch.setattr(ale.ALEBenchScorer, "score_source", checked_score)
    try:
        runner.setup()
        runner.run()
    finally:
        runner.teardown()
    status = current_status()
    assert status["phase"] == ("error" if failing_round else "completed")
    assert status["current_round"] == (failing_round or 5)
    assert status["completed_rounds"] == (failing_round - 1 if failing_round else 5)
    assert len(observed) == (failing_round or 5)
    assert status["total_rounds"] == 5


def test_progress_write_failure_preserves_readable_status_and_other_samples(
    tmp_path, monkeypatch
):
    from alphadiana.workflows.progress import ALEFeedbackProgress

    first = ALEFeedbackProgress(
        tmp_path / "sample_0.json",
        tmp_path / "sample_0.jsonl",
        run_id="run",
        task_id="task",
        sample_index=0,
        attempt_id="first",
    )
    second = ALEFeedbackProgress(
        tmp_path / "sample_1.json",
        tmp_path / "sample_1.jsonl",
        run_id="run",
        task_id="task",
        sample_index=1,
        attempt_id="second",
    )
    first.update("solver", current_round=3)
    second.update("solver", current_round=8)
    original = (tmp_path / "sample_0.json").read_bytes()

    def unavailable(_source, _target):
        raise OSError("fixture storage unavailable")

    monkeypatch.setattr("alphadiana.workflows.progress.os.replace", unavailable)
    first.update("public", current_round=3)
    assert (tmp_path / "sample_0.json").read_bytes() == original
    assert json.loads((tmp_path / "sample_1.json").read_text())["current_round"] == 8
    assert len(list(tmp_path.iterdir())) == 4


def _workspace_agent(protocol):
    agent = PiAgent()
    agent.setup(
        {**protocol.config.agent_config, "workspace_output_file": "solution.cpp"}
    )
    return agent


@pytest.mark.parametrize("answer", ["", "```cpp\nint main() { return 7; }\n```"])
def test_runner_single_rollout_binds_public_score_to_workspace_file(
    protocol, monkeypatch, answer
):
    from alphadiana.workflows.runner import Runner

    run = protocol

    def write_outputs(workspace):
        (workspace / "solution.cpp").write_bytes(run.sources[0].encode())
        (workspace / "not-selected.txt").write_text("Do not capture this file.")

    run.workspace_writer = write_outputs
    run.bridge_answer = answer
    config = replace(
        run.config,
        agent_config={
            **run.config.agent_config,
            "workspace_output_file": "solution.cpp",
        },
        scorer_config={"evaluation_mode": "public", "submission_source": "workspace"},
        ale_feedback=None,
    )
    monkeypatch.setattr(ale.ALEBenchBenchmark, "load_tasks", lambda self, _: [run.task])
    runner = Runner(config)
    try:
        runner.setup()
        runner.run()
        rows = runner.result_store.load()
    finally:
        runner.teardown()

    assert len(rows) == len(run.bridge_requests) == 1
    assert run.public_calls == [run.sources[0]] and run.private_calls == []
    assert "workspace_output_file" not in run.bridge_requests[0]["config"]
    row = rows[0]
    assert row["predicted"] == answer
    assert row["metadata"]["workspace_output_file"] == "solution.cpp"
    assert row["correct"] is True
    metadata = row["score_metadata"]
    assert metadata["submission_source"] == "workspace"
    assert metadata["submission_path"] == "solution.cpp"
    assert (
        metadata["source_sha256"] == hashlib.sha256(run.sources[0].encode()).hexdigest()
    )
    assert "case_results" not in metadata
    workspace_files = row["artifact_manifest"]["files"]["workspace_files"]
    assert set(workspace_files) == {"solution.cpp"}
    scored_file = runner.result_store.artifacts_dir / workspace_files["solution.cpp"]
    assert scored_file.read_bytes() == run.sources[0].encode()
    retained_mount = next(
        mount for mount in run.containers[0]["volumes"] if mount.endswith(":/work:rw")
    )
    assert not Path(retained_mount.removesuffix(":/work:rw")).exists()


@pytest.mark.parametrize("timeout", [False, True])
def test_pi_workspace_file_is_not_scored_when_missing_or_rollout_timed_out(
    protocol, timeout
):
    run = protocol
    if not timeout:
        run.sources[0] = None
    run.attachment_timeout = timeout
    agent = _workspace_agent(run)
    try:
        response = agent.solve(ale.ALEBenchBenchmark().public_task(run.task))
    finally:
        agent.teardown()

    assert response.finish_reason == ("timeout" if timeout else "completed")
    assert response.metadata["workspace_output_file"] == "solution.cpp"
    assert response.workspace_file_contents == {}
    scorer = ale.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public", "submission_source": "workspace"})
    result = scorer.score(run.task, response)
    assert result.score is None and "source_sha256" not in result.metadata
    assert run.public_calls == run.private_calls == []


@pytest.mark.parametrize("artifact", ["link", "fifo", "oversize", "invalid-utf8"])
def test_pi_workspace_capture_rejects_unsafe_file(protocol, tmp_path, artifact):
    def write_output(workspace):
        output = workspace / "solution.cpp"
        if artifact == "link":
            canary = tmp_path / "outside.cpp"
            canary.write_text("must not be read")
            output.symlink_to(canary)
        elif artifact == "fifo":
            os.mkfifo(output)
        elif artifact == "oversize":
            output.write_bytes(b"x" * (512 * 1024 + 1))
        else:
            output.write_bytes(b"invalid bytes: \xff")

    protocol.workspace_writer = write_output
    agent = _workspace_agent(protocol)
    try:
        with pytest.raises(ValueError, match="bounded regular UTF-8"):
            agent.solve(ale.ALEBenchBenchmark().public_task(protocol.task))
    finally:
        agent.teardown()
    assert protocol.public_calls == protocol.private_calls == []


@pytest.mark.parametrize(
    "config",
    [
        {"workspace_output_file": "../solution.cpp"},
        {"workspace_output_file": "subdir/solution.cpp"},
        {"workspace_output_file": "solution.cpp", "runtime": "process"},
        {"workspace_output_file": "solution.cpp", "training": {"enabled": False}},
    ],
)
def test_pi_workspace_output_config_fails_before_runtime(monkeypatch, config):
    def unexpected_runtime():
        pytest.fail("Invalid capture configuration opened the runtime")

    monkeypatch.setattr(invocation, "PodmanCLI", unexpected_runtime)
    with pytest.raises(ValueError, match="workspace_output_file"):
        PiAgent().setup({**make_config("fixture").agent_config, **config})
