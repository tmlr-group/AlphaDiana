"""Offline contract tests for evaluator-owned benchmark plugins."""

import importlib
import json
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.direct_llm.agent import DirectLLMAgent
from alphadiana.results.store import ResultStore

from alphadiana.benchmarks import ale_bench
from alphadiana.benchmarks.skydiscover import problems as evox_problems
from alphadiana.benchmarks.hle import verified as hle_verified


@pytest.mark.parametrize(("legacy_name", "implementation"), [
    ("alphadiana.benchmarks.evox_problems", evox_problems),
    ("alphadiana.benchmarks.hle_verified", hle_verified),
])
def test_benchmark_module_alias_preserves_identity(legacy_name, implementation):
    assert importlib.import_module(legacy_name) is implementation


@pytest.mark.parametrize("benchmark_type", [
    ale_bench.ALEBenchBenchmark, evox_problems.EvoXProblemsBenchmark,
    hle_verified.HLEVerifiedBenchmark,
])
def test_solver_projection_excludes_evaluator_bindings(benchmark_type):
    task = BenchmarkTask("one", "Public statement", "PRIVATE_GOLD", {
        "repository_path": "/private/evaluator", "evaluator": "PRIVATE_EVALUATOR",
        "private_seeds_digest": "PRIVATE_SEEDS", "answer_type": "PRIVATE_POLICY",
        "sample_index": 2, "execution_id": "execution",
    }, {"image_1": b"image", "image_1_mime": b"image/png"})
    public = benchmark_type().public_task(task)
    assert public.problem == task.problem and public.task_id == task.task_id
    assert public.ground_truth is None
    assert public.metadata == {"sample_index": 2, "execution_id": "execution"}
    assert public.attachments == task.attachments
    assert "PRIVATE" not in str(public)
    public.attachments.clear()
    assert task.attachments


def response(answer, *, raw_output="", metadata=None):
    return SimpleNamespace(answer=answer, raw_output=raw_output, metadata=metadata or {})


def direct_llm_response(monkeypatch, task, raw_output):
    agent = DirectLLMAgent()
    agent.setup(
        {
            "model": "fixture",
            "api_base": "https://model.invalid/v1",
            "stream": False,
            "capture_logprobs": False,
            "max_tokens": 64,
            "max_retries": 0,
        }
    )
    monkeypatch.setattr(
        agent,
        "_call_non_streaming",
        lambda _request: (raw_output, "stop", {}, "", []),
    )
    return agent.solve(task)


def test_hle_verified_loads_images_filters_and_hides_answers(monkeypatch):
    loaded = {}
    rows = [
        {
            "id": "one",
            "question": "Pick one",
            "answer": "B",
            "answer_type": "multipleChoice",
            "category": "math",
            "image": "data:image/png;base64,aW1hZ2U=",
        },
        {
            "id": "two",
            "question": "Name it",
            "answer": "Answer",
            "answer_type": "exactMatch",
            "category": "history",
            "image": None,
        },
    ]

    def load_dataset(*args, **kwargs):
        loaded.update(args=args, kwargs=kwargs)
        return rows

    monkeypatch.setattr(hle_verified, "load_dataset_with_retry", load_dataset)
    tasks = hle_verified.HLEVerifiedBenchmark().load_tasks({"answer_types": ["multipleChoice"]})
    assert len(tasks) == 1
    assert tasks[0].ground_truth == "B"
    assert loaded["kwargs"] == {
        "split": "train",
        "revision": "0bc83643672d4f68a5f89998617a639d85e7318b",
        "streaming": False,
    }
    assert tasks[0].attachments == {"image_1": b"image", "image_1_mime": b"image/png"}
    assert tasks[0].metadata["revision"] == loaded["kwargs"]["revision"]
    assert "B" not in tasks[0].problem

    scorer = hle_verified.HLEVerifiedScorer()
    scorer.setup({})
    result = scorer.score(tasks[0], response("The final answer is (b)."))
    assert result.correct and result.score == 1.0


def test_hle_verified_does_not_attribute_local_rows_to_hub_revision(tmp_path, monkeypatch):
    import datasets

    local_dataset = tmp_path / "fixture"
    local_dataset.mkdir()
    (local_dataset / "train.jsonl").write_text(
        json.dumps({"id": "local", "question": "Pick one", "answer": "B"}) + "\n"
    )
    monkeypatch.setattr(datasets.config, "HF_DATASETS_CACHE", tmp_path / "cache")
    [task] = hle_verified.HLEVerifiedBenchmark().load_tasks({
        "dataset": str(local_dataset),
        "revision": "unused-hub-revision",
    })

    assert task.metadata["source"] == str(local_dataset)
    assert task.metadata["source_kind"] == "local"
    assert task.metadata["revision"] is None
    assert task.metadata["dataset_fingerprint"]


def test_hle_verified_reuses_diana_exact_match_choice_handling():
    scorer = hle_verified.HLEVerifiedScorer()
    scorer.setup({})
    task = BenchmarkTask(
        "hle_verified_choice",
        "Pick one",
        "B",
        {"answer_type": "multipleChoice", "category": "fixture"},
    )

    assert scorer.score(task, response("(B)")).correct
    assert scorer.score(task, response(r"\boxed{B}")).correct

    task.ground_truth = "C"
    result = scorer.score(
        task,
        response("Answer: Cannot determine from the information given."),
    )
    assert not result.correct
    assert result.score == 0.0


def test_hle_verified_uses_semantic_judge_without_leaking_key(monkeypatch):
    seen = {}

    class JudgeResponse:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"correct": true, "rationale": "equivalent"}'},
                    }
                ]
            }

    def post(url, **kwargs):
        seen.update(url=url, **kwargs)
        return JudgeResponse()

    monkeypatch.setattr("alphadiana.scorer.llm_judge._requests", SimpleNamespace(post=post))
    scorer = hle_verified.HLEVerifiedScorer()
    scorer.setup({"api_key": "secret", "api_base": "https://judge.invalid/v1"})
    task = BenchmarkTask(
        "hle_verified_one",
        "What is one half?",
        "0.5",
        {"answer_type": "exactMatch", "category": "math"},
    )
    result = scorer.score(task, response("50 percent"))
    assert result.correct and result.score == 1.0
    assert seen["headers"] == {
        "Content-Type": "application/json",
        "Authorization": "Bearer secret",
    }
    assert "secret" not in str(seen["json"])


def test_hle_verified_reuses_diana_transient_error_retries(monkeypatch):
    calls = []

    class JudgeResponse:
        headers = {}

        def __init__(self, status_code, content=None):
            self.status_code = status_code
            self._content = content

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": self._content}}]}

    responses = iter(
        [
            JudgeResponse(502),
            JudgeResponse(200, '{"correct": true, "rationale": "equivalent"}'),
        ]
    )

    def post(*args, **kwargs):
        calls.append((args, kwargs))
        return next(responses)

    monkeypatch.setattr("alphadiana.scorer.llm_judge._requests", SimpleNamespace(post=post))
    monkeypatch.setattr(time, "sleep", lambda _delay: None)
    monkeypatch.setattr("random.uniform", lambda _start, _end: 0.0)
    scorer = hle_verified.HLEVerifiedScorer()
    scorer.setup({"api_key": "secret", "api_base": "https://judge.invalid/v1"})
    task = BenchmarkTask(
        "hle_verified_retry",
        "What is one half?",
        "0.5",
        {"answer_type": "exactMatch", "category": "math"},
    )

    result = scorer.score(task, response("50 percent"))

    assert result.correct and result.score == 1.0
    assert result.rationale == "equivalent"
    assert len(calls) == 2


def test_hle_verified_exhausted_judge_failure_is_invalid_evidence(monkeypatch):
    calls = []

    class JudgeResponse:
        status_code = 502
        headers = {}

        def raise_for_status(self):
            raise RuntimeError("HTTP 502")

    def post(*args, **kwargs):
        calls.append((args, kwargs))
        return JudgeResponse()

    monkeypatch.setattr("alphadiana.scorer.llm_judge._requests", SimpleNamespace(post=post))
    monkeypatch.setattr(time, "sleep", lambda _delay: None)
    monkeypatch.setattr("random.uniform", lambda _start, _end: 0.0)
    scorer = hle_verified.HLEVerifiedScorer()
    scorer.setup({"api_key": "secret", "api_base": "https://judge.invalid/v1"})
    task = BenchmarkTask(
        "hle_verified_exhausted",
        "What is one half?",
        "0.5",
        {"answer_type": "exactMatch", "category": "math"},
    )
    agent_response = response("50 percent")

    with pytest.raises(hle_verified.HLEJudgeUnavailableError) as caught:
        scorer.score(task, agent_response)

    assert len(calls) == 3
    assert caught.value.metadata == {"error": "HTTP 502"}
    assert agent_response.metadata["hle_judge"] == {
        "valid_evaluation": False,
        "error": "HTTP 502",
    }


def test_ale_bench_loader_and_private_scorer_use_official_session(monkeypatch, tmp_path):
    data_root = tmp_path / "ale-data"
    data_root.mkdir()
    constraints = SimpleNamespace(time_limit=2, memory_limit=1024)
    problem = SimpleNamespace(
        statement="Optimize this.",
        constraints=constraints,
        statement_images={},
        metadata=SimpleNamespace(score_type="maximize"),
    )
    seeds = SimpleNamespace(public=[1, 2], private=[3, 4])
    data = SimpleNamespace(
        list_problem_ids=lambda **_: ["ahc999"],
        load_problem=lambda **_: (problem, seeds, None, None, data_root),
    )
    sessions = []

    class Session:
        public_seeds = [1, 2]
        _private_seeds = [3, 4]

        @staticmethod
        def result():
            return SimpleNamespace(
                overall_absolute_score=12,
                overall_relative_score=None,
                overall_judge_result=SimpleNamespace(value="ACCEPTED"),
                allow_score_non_ac=False,
                case_results=[SimpleNamespace(judge_result=SimpleNamespace(value="ACCEPTED"))],
            )

        def public_eval(self, code, **kwargs):
            assert code == (
                "#include <iostream>\n"
                "int main() {\n"
                "    int answer = 42;\n"
                "    std::cout << answer;\n"
                "    return 0;\n"
                "}"
            )
            assert kwargs["code_language"] == "cpp20"
            return self.result()

        def private_eval(self, code, **kwargs):
            assert code == (
                "#include <iostream>\n"
                "int main() {\n"
                "    int answer = 42;\n"
                "    std::cout << answer;\n"
                "    return 0;\n"
                "}"
            )
            assert kwargs["code_language"] == "cpp20"
            return self.result(), 3, 0.75

        def close(self):
            self.closed = True

    def start(**kwargs):
        assert kwargs["problem_id"] == "ahc999"
        session = Session()
        sessions.append(session)
        return session

    fake_ale = SimpleNamespace(start=start)
    monkeypatch.setattr(ale_bench, "_require_ale_bench", lambda: (fake_ale, data))
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")

    task = ale_bench.ALEBenchBenchmark().load_tasks(
        {"problem_ids": ["ahc999"], "lite_version": True}
    )[0]
    assert not data_root.exists()
    assert "[3, 4]" not in str(task.metadata)
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "private"})
    agent_response = direct_llm_response(
        monkeypatch,
        task,
        "```cpp\n#include <iostream>\n"
        "int main() {\n"
        "    int answer = 42;\n"
        "    std::cout << answer;\n"
        "    return 0;\n"
        "}\n```",
    )
    assert agent_response.answer == "42;"
    result = scorer.score(task, agent_response)
    assert result.correct and result.score == 0.75
    assert result.metadata["evaluation_mode"] == "private"
    assert sessions[0].closed

    public_scorer = ale_bench.ALEBenchScorer()
    public_scorer.setup({"evaluation_mode": "public"})
    public_result = public_scorer.score(task, agent_response)
    assert public_result.correct and 0.0 < public_result.score < 1.0
    assert public_result.metadata["absolute_score"] == 12
    assert public_result.metadata["relative_score"] is None
    assert sessions[1].closed


def test_ale_public_invalid_result_ranks_below_large_valid_minimum(monkeypatch):
    results = iter(
        [
            SimpleNamespace(
                overall_absolute_score=2_000_000_000,
                overall_relative_score=None,
                overall_judge_result=SimpleNamespace(value="ACCEPTED"),
                allow_score_non_ac=False,
                case_results=[SimpleNamespace(judge_result=SimpleNamespace(value="ACCEPTED"))],
            ),
            SimpleNamespace(
                overall_absolute_score=1,
                overall_relative_score=None,
                overall_judge_result=SimpleNamespace(value="WRONG_ANSWER"),
                allow_score_non_ac=False,
                case_results=[SimpleNamespace(judge_result=SimpleNamespace(value="WRONG_ANSWER"))],
            ),
        ]
    )

    class Session:
        public_seeds = [1]
        _private_seeds = [2]

        def public_eval(self, _code, **_kwargs):
            return next(results)

        def close(self):
            pass

    fake_ale = SimpleNamespace(start=lambda **_: Session())
    monkeypatch.setattr(ale_bench, "_require_ale_bench", lambda: (fake_ale, None))
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")
    task = BenchmarkTask(
        "ale_bench_min",
        "Minimize",
        "<protected ALE-Bench evaluator>",
        {
            "problem_id": "ahc999",
            "lite_version": True,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "minimize",
            "public_seed_count": 1,
            "public_seeds_digest": ale_bench._digest_values([1]),
            "private_seeds_digest": ale_bench._digest_values([2]),
        },
    )
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public"})

    valid = scorer.score(task, response("int main() { return 0; }"))
    invalid = scorer.score(task, response("int main() { return 0; }"))

    assert valid.correct and valid.score > 0
    assert not invalid.correct
    assert invalid.score < valid.score
    assert invalid.score < 0


def test_ale_minimization_never_rewards_missing_accepted_cases():
    accepted = SimpleNamespace(judge_result=SimpleNamespace(value="ACCEPTED"))
    wrong = SimpleNamespace(judge_result=SimpleNamespace(value="WRONG_ANSWER"))

    def result(cases, absolute):
        return SimpleNamespace(
            overall_judge_result=SimpleNamespace(
                value="ACCEPTED" if all(case is accepted for case in cases) else "WRONG_ANSWER"
            ),
            allow_score_non_ac=True,
            overall_absolute_score=absolute,
            case_results=cases,
        )

    full, _ = ale_bench._public_search_reward(
        result([accepted, accepted], 100),
        score_type="minimize",
        public_seed_count=2,
        failure_score=-1000,
    )
    partial, _ = ale_bench._public_search_reward(
        result((accepted, wrong), 1),
        score_type="minimize",
        public_seed_count=2,
        failure_score=-1000,
    )
    none, _ = ale_bench._public_search_reward(
        result([wrong, wrong], 0),
        score_type="minimize",
        public_seed_count=2,
        failure_score=-1000,
    )
    assert full > partial >= 0 > none


def test_ale_official_session_failure_is_not_a_measured_candidate(monkeypatch):
    from alphadiana.benchmarks.base import BenchmarkTask

    def failed_start(**_kwargs):
        raise OSError("docker down")

    monkeypatch.setattr(
        ale_bench,
        "_require_ale_bench",
        lambda: (SimpleNamespace(start=failed_start), None),
    )
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")
    task = BenchmarkTask(
        "ale_bench_failure",
        "Public problem",
        "<protected ALE-Bench evaluator>",
        {
            "problem_id": "ahc999",
            "lite_version": True,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "maximize",
            "public_seed_count": 1,
            "public_seeds_digest": ale_bench._digest_values([1]),
            "private_seeds_digest": ale_bench._digest_values([2]),
        },
    )
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public"})
    with pytest.raises(ale_bench.ALEBenchEvaluationError, match="official|Official"):
        scorer.score(task, response("int main() { return 0; }"))




def test_ale_public_scoring_uses_official_result_defaults(monkeypatch):
    try:
        result_module = pytest.importorskip("ale_bench.result")
    except OSError as exc:
        pytest.skip(f"ALE-Bench native Cairo dependency is unavailable: {exc}")
    accepted_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.ACCEPTED,
        message="",
        absolute_score=6,
        execution_time=0.01,
        memory_usage=1024,
    )
    wrong_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.WRONG_ANSWER,
        message="",
        absolute_score=999,
        execution_time=0.01,
        memory_usage=1024,
    )
    results = iter(
        [
            result_module.Result(
                allow_score_non_ac=False,
                resource_usage=result_module.ResourceUsage(),
                case_results=[accepted_case, accepted_case],
            ),
            result_module.Result(
                allow_score_non_ac=True,
                resource_usage=result_module.ResourceUsage(),
                case_results=[
                    accepted_case.model_copy(update={"absolute_score": 12}),
                    wrong_case,
                ],
            ),
        ]
    )

    class Session:
        public_seeds = [1, 2]
        _private_seeds = [3]

        def public_eval(self, _code, **_kwargs):
            return next(results)

        def close(self):
            pass

    monkeypatch.setattr(
        ale_bench,
        "_require_ale_bench",
        lambda: (SimpleNamespace(start=lambda **_: Session()), None),
    )
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")
    task = BenchmarkTask(
        "ale_bench_official_result",
        "Maximize",
        "<protected ALE-Bench evaluator>",
        {
            "problem_id": "ahc999",
            "lite_version": True,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "maximize",
            "public_seed_count": 2,
            "public_seeds_digest": ale_bench._digest_values([1, 2]),
            "private_seeds_digest": ale_bench._digest_values([3]),
        },
    )
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public"})

    accepted = scorer.score(task, response("int main() { return 0; }"))
    partial = scorer.score(task, response("int main() { return 0; }"))

    assert accepted.correct
    assert accepted.metadata["relative_score"] is None
    assert accepted.metadata["absolute_score"] == 12
    assert not partial.correct
    assert 0 < partial.score < 0.5 < accepted.score
    assert partial.metadata["absolute_score"] == 12
    assert partial.metadata["allow_score_non_ac"] is True


def test_ale_public_scoring_never_rewards_compilation_errors(monkeypatch):
    """A submission that never ran must not outrank valid solutions.

    For minimize problems the bounded transform maps an absolute score of 0
    to the maximum reward; compilation and internal errors carry a score of
    0 that is explicitly not a measurement upstream, so they fall back to
    the configured failure score (issue #14 review finding).
    """
    result_module = pytest.importorskip("ale_bench.result")
    compilation_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.COMPILATION_ERROR,
        message="",
        absolute_score=0,
        execution_time=0.0,
        memory_usage=0,
    )
    accepted_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.ACCEPTED,
        message="",
        absolute_score=500,
        execution_time=0.01,
        memory_usage=1024,
    )
    results = iter(
        [
            result_module.Result(
                allow_score_non_ac=True,
                resource_usage=result_module.ResourceUsage(),
                case_results=[compilation_case, compilation_case],
            ),
            result_module.Result(
                allow_score_non_ac=True,
                resource_usage=result_module.ResourceUsage(),
                case_results=[accepted_case, accepted_case],
            ),
        ]
    )

    class Session:
        public_seeds = [1, 2]
        _private_seeds = [3]

        def public_eval(self, _code, **_kwargs):
            return next(results)

        def close(self):
            pass

    monkeypatch.setattr(
        ale_bench,
        "_require_ale_bench",
        lambda: (SimpleNamespace(start=lambda **_: Session()), None),
    )
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")
    task = BenchmarkTask(
        "ale_bench_compilation_error",
        "0",
        "<protected ALE-Bench evaluator>",
        {
            "problem_id": "ahc999",
            "lite_version": True,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "minimize",
            "public_seed_count": 2,
            "public_seeds_digest": ale_bench._digest_values([1, 2]),
            "private_seeds_digest": ale_bench._digest_values([3]),
        },
    )
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public"})

    broken = scorer.score(task, response("int main() { syntax error }"))
    valid = scorer.score(task, response("int main() { return 0; }"))

    assert not broken.correct
    assert broken.score == scorer._failure_score
    assert broken.score < valid.score
    assert valid.score > 0


def test_ale_public_scoring_never_rewards_all_non_accepted_results(monkeypatch):
    """An empty accepted-case sum is not a measurement either.

    On minimize problems every non-AC judge result yields an upstream
    absolute score summed over zero accepted cases; without this guard the
    transform would rank a submission that timed out on every public seed
    as a perfect solution (round-36 review finding).
    """
    result_module = pytest.importorskip("ale_bench.result")
    timeout_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.TIME_LIMIT_EXCEEDED,
        message="",
        absolute_score=0,
        execution_time=10.0,
        memory_usage=1024,
    )
    accepted_case = result_module.CaseResult(
        judge_result=result_module.JudgeResult.ACCEPTED,
        message="",
        absolute_score=40,
        execution_time=0.01,
        memory_usage=1024,
    )
    results = iter(
        [
            result_module.Result(
                allow_score_non_ac=True,
                resource_usage=result_module.ResourceUsage(),
                case_results=[timeout_case, timeout_case],
            ),
            result_module.Result(
                allow_score_non_ac=True,
                resource_usage=result_module.ResourceUsage(),
                case_results=[accepted_case, accepted_case],
            ),
        ]
    )

    class Session:
        public_seeds = [1, 2]
        _private_seeds = [3]

        def public_eval(self, _code, **_kwargs):
            return next(results)

        def close(self):
            pass

    monkeypatch.setattr(
        ale_bench,
        "_require_ale_bench",
        lambda: (SimpleNamespace(start=lambda **_: Session()), None),
    )
    monkeypatch.setattr(ale_bench, "_package_version", lambda: "fixture")
    task = BenchmarkTask(
        "ale_bench_all_timeout",
        "0",
        "<protected ALE-Bench evaluator>",
        {
            "problem_id": "ahc999",
            "lite_version": True,
            "code_language": "cpp20",
            "judge_version": "202301",
            "ale_bench_version": "fixture",
            "score_type": "minimize",
            "public_seed_count": 2,
            "public_seeds_digest": ale_bench._digest_values([1, 2]),
            "private_seeds_digest": ale_bench._digest_values([3]),
        },
    )
    scorer = ale_bench.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public"})

    timed_out = scorer.score(task, response("while(true){}"))
    working = scorer.score(task, response("int main() { return 0; }"))

    assert not timed_out.correct
    assert timed_out.score == scorer._failure_score
    assert timed_out.score < working.score
    assert working.correct


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.mark.parametrize("containerized", [False, True])
@pytest.mark.parametrize(
    ("metrics", "artifacts", "failure_stage", "close_raises"),
    [
        ({"combined_score": 1.25}, {"status": "success"}, None, False),
        ({"combined_score": 0.0}, {}, None, False),
        ({"combined_score": 0.0, "error": "invalid-source-smoke"}, {}, None, False),
        ({"combined_score": -3.5, "error": "candidate failed"}, {}, None, False),
        ({"validity": 0.0, "error": "Invalid shapes"}, {}, None, False),
        ({"validity": 0.0, "combined_score": 0.0, "error": "Timeout"}, {}, None, False),
        ({"combined_score": 0.0, "error": "invalid syntax"}, {}, None, False),
        ({"combined_score": 0.0, "validity": 0.0}, {}, None, False),
        ({"combined_score": 0.0}, {"error": "failed", "status": "error"}, None, False),
        (
            {"combined_score": 0.0},
            {"error": "failed", "status": "error", "traceback": "wrapper exception"},
            "result",
            False,
        ),
        (
            {"combined_score": 0.0},
            {"error": "evaluate() returned list, expected dict", "status": "error"},
            "result",
            False,
        ),
        ({"error": 0.0, "timeout": True}, {}, "result", False),
        ({"timeout": True}, {}, "result", False),
        ({}, {"status": "timeout"}, "result", False),
        ({"combined_score": 1.25, "timeout": True}, {}, "result", False),
        (
            {"combined_score": 0.0, "timeout": True, "error": "Timeout"},
            {},
            "result",
            False,
        ),
        ({"error": 0.0, "disk_space_error": True}, {}, "result", False),
        ({"combined_score": 0.0, "error": 0.0}, {}, "result", False),
        ({"combined_score": 0.0}, {"status": "error"}, "result", False),
        ({"combined_score": 0.0}, {"exit_code": "1"}, "result", False),
        ({"combined_score": 0.0}, {"raw_output": "not-json"}, "result", False),
        ({"combined_score": 0.0}, {"status": "timeout"}, "result", False),
        ({"combined_score": 0.0}, {"status": "timeout", "error": "Timeout"}, "result", False),
        ({"combined_score": 0.0}, {"status": "unknown"}, "result", False),
        ({"combined_score": 0.0}, {"error": ""}, None, False),
        ({"combined_score": 0.0}, {"error": None}, "result", False),
        ({"combined_score": "nan", "error": "candidate failed"}, {}, "execution", False),
        ({"combined_score": "nan"}, {}, "execution", False),
        ({}, {}, "execution", False),
        ({"combined_score": 1.25}, {}, "cleanup", True),
    ],
)
def test_evox_problem_uses_pinned_tree_and_protected_evaluator(
    monkeypatch, tmp_path, containerized, metrics, artifacts, failure_stage, close_raises
):
    root = tmp_path / "skydiscover-checkout"
    problem = root / "benchmarks" / "fixture"
    package = root / "skydiscover"
    evaluation = package / "evaluation"
    utils = package / "utils"
    problem.mkdir(parents=True)
    evaluation.mkdir(parents=True)
    utils.mkdir(parents=True)
    (problem / "initial_program.py").write_text("seed = 1\n")
    (problem / "evaluator.py").write_text("PROTECTED = 'evaluator-only'\n")
    if containerized:
        container = problem / "evaluator"
        container.mkdir()
        (container / "Dockerfile").write_text("FROM fixture\n")
        (container / "evaluate.sh").write_text("# protected evaluator-only\n")
    (problem / "config.yaml").write_text(
        "prompt:\n  system_message: Improve the score.\n"
        "evaluator:\n  timeout: 17\n  cascade_evaluation: false\n"
    )
    (package / "__init__.py").write_text("")
    (utils / "__init__.py").write_text("")
    (utils / "code_utils.py").write_text(
        "import re\n"
        "def parse_full_rewrite(llm_response, language='python'):\n"
        "    matches = re.findall(r'```' + language + r'\\n(.*?)```', llm_response, re.DOTALL)\n"
        "    if matches:\n"
        "        return matches[0].strip()\n"
        "    matches = re.findall(r'```(.*?)```', llm_response, re.DOTALL)\n"
        "    return matches[0].strip() if matches else llm_response\n"
    )
    (package / "config.py").write_text(
        "class EvaluatorConfig:\n"
        "    def __init__(self, **kwargs):\n"
        "        self.__dict__.update(kwargs)\n"
    )
    (evaluation / "__init__.py").write_text(
        "class Result:\n"
        f"    metrics = {metrics!r}\n"
        f"    artifacts = {artifacts!r}\n"
        "instances = []\n"
        "class Evaluator:\n"
        "    def __init__(self):\n"
        "        self.closed = False\n"
        "        instances.append(self)\n"
        "    async def evaluate_program(self, source, program_id, mode='train'):\n"
        "        assert source == "
        "'def evaluate():\\n    result = 10\\n    return result'\n"
        "        assert mode == 'train'\n"
        "        return Result()\n"
        "    def close(self):\n"
        "        self.closed = True\n"
        f"        if {close_raises!r}: raise RuntimeError('cleanup failed')\n"
        "def create_evaluator(config, max_concurrent=1):\n"
        "    assert config.timeout == 17\n"
        "    return Evaluator()\n"
    )
    _git(root, "init")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "config", "user.name", "Fixture")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "fixture")
    revision = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()

    task = evox_problems.EvoXProblemsBenchmark().load_tasks(
        {
            "repository_path": str(root),
            "revision": revision,
            "problems": [{"path": "benchmarks/fixture"}],
        }
    )[0]
    assert "seed = 1" in task.problem
    assert "evaluator-only" not in task.problem
    assert "evaluator-only" not in str(task.metadata)
    scorer = evox_problems.EvoXProblemsScorer()
    scorer.setup({"failure_score": -123.0})
    podman_calls = []

    def podman_evaluator(benchmark_dir, config, max_concurrent):
        podman_calls.append((benchmark_dir, max_concurrent))
        assert config.evaluation_file == benchmark_dir
        assert config.timeout == 17
        result = sys.modules["skydiscover.evaluation"].Evaluator()
        result.image_tag = "sha256:fixture"
        return result

    monkeypatch.setitem(
        sys.modules,
        "alphadiana.benchmarks.skydiscover._problems.podman",
        SimpleNamespace(PodmanEvaluator=podman_evaluator),
    )
    try:
        agent_response = direct_llm_response(
            monkeypatch,
            task,
            "```python\ndef evaluate():\n    result = 10\n    return result\n```",
        )
        assert agent_response.answer == "10"
        if failure_stage:
            with pytest.raises(evox_problems.EvoXEvaluationError) as caught:
                scorer.score(task, agent_response)
            assert caught.value.error_type == "verifier_error"
            assert caught.value.stage == failure_stage
            assert caught.value.partial_response is agent_response
            assert agent_response.metadata["evox_evaluation"]["valid_evaluation"] is False
            assert "protected evaluator detail" not in str(caught.value)
            if metrics.get("timeout") or artifacts.get("status") == "timeout":
                assert agent_response.metadata["evox_evaluation"]["timed_out"] is True
                assert agent_response.metadata["evox_evaluation"]["timeout_seconds"] == 17
            store = ResultStore(str(tmp_path / "results"), "failed-evaluation")
            store.append_error(
                task,
                error={"error_type": caught.value.error_type, "message": str(caught.value)},
                response=caught.value.partial_response,
            )
            row = store.load()[0]
            assert row["score"] is None
            assert row["score_status"] == "verifier_error"
            summary = ReportGenerator().generate(store)
            assert summary.failed == 1 and summary.valid_scored == 0
        else:
            result = scorer.score(task, agent_response)
            returned_error = "error" in metrics or "error" in artifacts
            assert result.correct is (not returned_error and metrics.get("validity", 1) != 0)
            assert result.score == metrics.get("combined_score", scorer._failure_score)
            assert result.metadata["mode"] == "train"
            assert result.predicted == "<submitted source>"
            assert result.metadata["revision"] == revision
            assert result.metadata["artifact_keys"] == sorted(artifacts)
            assert result.metadata["container_runtime"] == ("podman" if containerized else None)
            assert result.metadata["evaluator_image"] == (
                "sha256:fixture" if containerized else None
            )
            assert "error" not in result.metadata
            if returned_error:
                assert result.metadata["candidate_error"] == metrics.get(
                    "error", artifacts.get("error")
                )
            store = ResultStore(str(tmp_path / "results"), "candidate-result")
            store.append(task, agent_response, result)
            row = store.load()[0]
            assert row["score_status"] == "valid_scored"
            assert row["score"] == result.score
        assert sys.modules["skydiscover.evaluation"].instances[0].closed
        assert podman_calls == ([(str(problem / "evaluator"), 1)] if containerized else [])
    finally:
        for name in list(sys.modules):
            if name == "skydiscover" or name.startswith("skydiscover."):
                sys.modules.pop(name, None)


def test_evox_problem_rejects_dirty_or_unpinned_checkout(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    _git(root, "init")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "config", "user.name", "Fixture")
    marker = root / "tracked"
    marker.write_text("one")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "fixture")
    revision = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    marker.write_text("two")
    with pytest.raises(ValueError, match="clean"):
        evox_problems.EvoXProblemsBenchmark().load_tasks(
            {"repository_path": str(root), "revision": revision, "problems": ["tracked"]}
        )


def test_evox_checkout_failure_raises_instead_of_returning_reward(monkeypatch):
    def unavailable(*args):
        raise RuntimeError("checkout is unavailable")

    monkeypatch.setattr(evox_problems, "_verify_checkout", unavailable)
    task = BenchmarkTask("fixture", "public", "private", {"repository_path": "x", "revision": "x"})
    with pytest.raises(evox_problems.EvoXEvaluationError) as caught:
        evox_problems.EvoXProblemsScorer().score(task, response("print(1)"))
    assert caught.value.error_type == "verifier_error"
    assert caught.value.stage == "execution"


@pytest.mark.parametrize("failure_score", [float("nan"), float("inf"), -float("inf")])
def test_evox_failure_score_must_be_finite(failure_score):
    with pytest.raises(ValueError, match="finite"):
        evox_problems.EvoXProblemsScorer().setup({"failure_score": failure_score})
