"""Contract tests for a caller-owned Frontier-CS algorithmic judge."""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.skydiscover import frontier_cs
from alphadiana.benchmarks.skydiscover.frontier_cs import (
    FrontierCSBenchmark,
    FrontierCSEvaluationError,
    FrontierCSScorer,
)
from alphadiana.results.score_contract import is_measured_continuous


def _checkout(root, files):
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True
        ).strip()

    git("init", "-q")
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Fixture",
    )
    return git("rev-parse", "HEAD")


@pytest.fixture
def benchmark_config(tmp_path):
    sky = tmp_path / "SkyDiscover"
    frontier = tmp_path / "Frontier-CS"
    sky_revision = _checkout(
        sky,
        {
            "benchmarks/frontier-cs-eval/config.yaml": (
                "prompt:\n  system_message: |\n"
                "    {{literal}}\n    {problem_statement}\n    {problem_constraints}\n"
            ),
            "benchmarks/frontier-cs-eval/initial_program.cpp": "int main() {}\n",
        },
    )
    frontier_revision = _checkout(
        frontier,
        {
            "algorithmic/problems/7/statement.txt": "Task seven. Input constraints.\n",
            "algorithmic/problems/7/config.yaml": "time: 2s\nmemory: 256m\n",
            "algorithmic/problems/7/testdata/secret.in": "Never public\n",
        },
    )
    return {
        "repository_path": str(sky),
        "revision": sky_revision,
        "frontier_repository_path": str(frontier),
        "frontier_revision": frontier_revision,
        "problem_ids": [7],
    }


@pytest.fixture
def task(benchmark_config):
    return FrontierCSBenchmark().load_tasks(benchmark_config)[0]


@pytest.fixture
def scorer():
    scorer = FrontierCSScorer()
    scorer.setup({"judge_url": "http://judge.example:8081", "poll_interval": 0.001})
    return scorer


def _response(body, *, content=b"", status=200):
    return SimpleNamespace(status_code=status, json=lambda: body, content=content)


def test_loads_official_statement_seed_and_constraints(task):
    assert task.task_id == "frontier_cs_7"
    assert "Task seven. Input constraints." in task.problem
    assert "Time limit: 2s" in task.problem
    assert "{{literal}}" in task.problem
    assert "int main() {}" in task.problem
    assert "Never public" not in task.problem
    public = FrontierCSBenchmark().public_task(task)
    assert public.ground_truth is None and public.metadata == {}


def test_pinned_assets_must_be_clean(benchmark_config):
    (Path(benchmark_config["frontier_repository_path"]) / "extra").write_text("changed")
    with pytest.raises(ValueError, match="clean"):
        FrontierCSBenchmark().load_tasks(benchmark_config)


def test_live_statement_mismatch_fails_admission(task, scorer, monkeypatch):
    monkeypatch.setattr(
        frontier_cs.requests,
        "request",
        lambda *_a, **_kw: _response(None, content=b"a different problem statement"),
    )
    with pytest.raises(
        FrontierCSEvaluationError, match="differs from the pinned checkout"
    ):
        scorer.validate_task(task)


def test_bounded_score_is_primary_even_for_partial_credit(task, scorer, monkeypatch):
    answers = iter(
        [
            _response(None, content=b"Task seven. Input constraints.\n"),
            _response({"sid": 12}),
            _response({"status": "queued"}),
            _response(
                {
                    "status": "done",
                    "score": 29.5,
                    "scoreUnbounded": 128,
                    "passed": False,
                    "cases": [{}],
                }
            ),
        ]
    )
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return next(answers)

    monkeypatch.setattr(frontier_cs.requests, "request", request)
    scorer.validate_task(task)
    score = scorer.score(
        task,
        SimpleNamespace(
            answer="0",
            raw_output="```cpp\n// EVOLVE-BLOCK-START\nint main() {}\n```",
        ),
    )
    assert [str(url).split(":8081")[1] for _, url, _ in calls] == [
        "/problem/7/statement",
        "/submit",
        "/result/12",
        "/result/12",
    ]
    assert calls[1][2]["json"] == {"pid": "7", "lang": "cpp", "code": "int main() {}"}
    assert not calls[1][2]["allow_redirects"]
    assert score.correct is None and score.metadata["passed"] is False
    assert score.metadata["case_count"] == 1
    assert score.score == 29.5 and score.metadata["metrics"]["score_unbounded"] == 128
    assert is_measured_continuous(
        {
            "correct": score.correct,
            "score": score.score,
            "score_metadata": score.metadata,
        }
    )


@pytest.mark.parametrize(
    ("terminal", "match"),
    [
        (
            {
                "status": "error",
                "error": "Error: checker compile failed: file not found",
            },
            "judge error",
        ),
        ({"status": "done", "passed": False}, "malformed score"),
        (
            {"status": "done", "passed": True, "score": 0, "cases": []},
            "no judged cases",
        ),
        ({"status": "unavailable"}, "unknown judge status"),
    ],
)
def test_judge_failures_do_not_create_scores(
    task, scorer, monkeypatch, terminal, match
):
    answers = iter([_response({"sid": 15}), _response(terminal)])
    monkeypatch.setattr(
        frontier_cs.requests, "request", lambda *_a, **_kw: next(answers)
    )
    with pytest.raises(FrontierCSEvaluationError, match=match) as exc_info:
        scorer.score(task, SimpleNamespace(answer="int main() {}"))
    assert exc_info.value.error_type == "verifier_error"


def test_official_compilation_rejection_is_measured_zero(task, scorer, monkeypatch):
    answers = iter(
        [
            _response({"sid": 13}),
            _response(
                {
                    "status": "error",
                    "error": "Error: compile failed: main.cpp:1:4: error: test",
                }
            ),
        ]
    )
    monkeypatch.setattr(
        frontier_cs.requests, "request", lambda *_a, **_kw: next(answers)
    )
    score = scorer.score(task, SimpleNamespace(answer="int dectective;"))
    assert score.score == 0.0
    assert score.metadata["candidate_error"] == "Compilation failed"
    assert score.metadata["metrics"] == {"combined_score": 0.0}
