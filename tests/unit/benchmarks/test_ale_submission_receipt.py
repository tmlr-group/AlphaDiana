"""Diana signs the source passed to the mocked official judge, not the display text."""

import hashlib
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.ale import ale_bench as ale
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore


SAVED_SOURCE = "\r\n// Saved naive program\r\nint main() { return 0; }\r\n"
ANSWER_SOURCE = "int main() { return 1; }"


@pytest.fixture
def judge(monkeypatch):
    data = SimpleNamespace(calls=[], verdict="ACCEPTED", cases=["ACCEPTED", "ACCEPTED"])

    class Session:
        public_seeds = [0, 1]
        _private_seeds = [10, 11]

        def public_eval(self, code, **kwargs):
            data.calls.append(("public", code, kwargs))
            return SimpleNamespace(
                overall_judge_result=SimpleNamespace(value=data.verdict),
                allow_score_non_ac=False,
                overall_absolute_score=50,
                overall_relative_score=None,
                case_results=[
                    SimpleNamespace(
                        judge_result=SimpleNamespace(value=verdict),
                        absolute_score=25,
                        message="fixture",
                    )
                    for verdict in data.cases
                ],
            )

        def close(self):
            pass

    monkeypatch.setattr(
        ale,
        "_require_ale_bench",
        lambda: (SimpleNamespace(start=lambda **_: Session()), None),
    )
    monkeypatch.setattr(ale, "_package_version", lambda: "fixture")
    return BenchmarkTask(
        "ale_bench_ahc008",
        "public task",
        "<protected placeholder>",
        {
            "problem_id": "ahc008",
            "lite_version": False,
            "ale_bench_version": "fixture",
            "code_language": "cpp20",
            "judge_version": "202301",
            "score_type": "maximize",
            "public_seed_count": 2,
            "public_seeds_digest": ale._digest_values(Session.public_seeds),
            "private_seeds_digest": ale._digest_values(Session._private_seeds),
        },
    ), data


@pytest.mark.parametrize("answer", [None, f"```cpp\n{ANSWER_SOURCE}\n```"])
def test_explicit_workspace_judges_and_hashes_exact_saved_source(judge, answer):
    task, observed = judge
    scorer = ale.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public", "submission_source": "workspace"})
    result = scorer.score(
        task,
        AgentResponse(
            answer=answer, workspace_file_contents={"solution.cpp": SAVED_SOURCE}
        ),
    )
    assert observed.calls[0][1] == SAVED_SOURCE
    assert result.correct
    assert (
        result.metadata["source_sha256"]
        == hashlib.sha256(SAVED_SOURCE.encode("utf-8")).hexdigest()
    )
    assert result.metadata["submission_source"] == "workspace"
    assert result.metadata["submission_path"] == "solution.cpp"
    assert "case_results" not in result.metadata


def test_exact_response_judges_selected_source_without_reparsing(judge):
    task, observed = judge
    scorer = ale.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public", "submission_source": "response"})
    result = scorer.score_exact_response(task, ANSWER_SOURCE)
    assert observed.calls[0][1] == ANSWER_SOURCE
    assert result.correct
    assert result.metadata["submission_source"] == "response"
    assert (
        result.metadata["source_sha256"]
        == hashlib.sha256(ANSWER_SOURCE.encode("utf-8")).hexdigest()
    )
    assert "submission_path" not in result.metadata


def test_ale_configures_container_api_timeout(monkeypatch):
    import docker.client as docker_client

    monkeypatch.setattr(docker_client, "DEFAULT_TIMEOUT_SECONDS", 60)
    ale._configure_docker_client_timeout()
    assert (
        docker_client.DEFAULT_TIMEOUT_SECONDS == ale.ALE_DOCKER_CLIENT_TIMEOUT_SECONDS
    )


@pytest.mark.parametrize("saved", [None, "  \n"])
def test_missing_workspace_does_not_fall_back_or_invent_a_judge_receipt(
    judge, saved, tmp_path
):
    task, observed = judge
    scorer = ale.ALEBenchScorer()
    scorer.setup({"evaluation_mode": "public", "submission_source": "workspace"})
    response = AgentResponse(
        answer=ANSWER_SOURCE,
        workspace_file_contents={} if saved is None else {"solution.cpp": saved},
    )
    result = scorer.score(task, response)
    assert result.score is None and not observed.calls
    assert result.metadata["outcome"] == "no_submission"
    assert (
        "judge_result" not in result.metadata and "source_sha256" not in result.metadata
    )
    store = ResultStore(
        str(tmp_path), "fixture", run_metadata={"benchmark_name": "ale_bench"}
    )
    store.append(task, response, result)
    row = store.load()[0]
    assert row["predicted"] == ANSWER_SOURCE
    assert row["score_status"] == "no_answer" and row["score"] is None


@pytest.mark.parametrize(
    "choice,expected", [(None, SAVED_SOURCE), ("response", ANSWER_SOURCE)]
)
def test_case_logging_preserves_legacy_default_and_allows_explicit_response(
    judge, choice, expected
):
    task, observed = judge
    scorer = ale.ALEBenchScorer()
    config = {"evaluation_mode": "public", "record_case_results": True}
    if choice is not None:
        config["submission_source"] = choice
    scorer.setup(config)
    answer = f"```cpp\n{ANSWER_SOURCE}\n```"
    result = scorer.score(
        task,
        AgentResponse(
            answer=answer, workspace_file_contents={"solution.cpp": SAVED_SOURCE}
        ),
    )
    assert observed.calls[0][1] == expected
    assert (
        result.metadata["source_sha256"]
        == hashlib.sha256(expected.encode()).hexdigest()
    )
    assert result.metadata["submission_source"] == (choice or "workspace")
    assert (
        result.metadata["public_seed_count"]
        == result.metadata["reported_case_count"]
        == 2
    )


def test_mixed_cases_cannot_be_reported_as_official_accepted(judge):
    task, observed = judge
    observed.cases[0] = "WRONG_ANSWER"
    scorer = ale.ALEBenchScorer()
    scorer.setup(
        {
            "evaluation_mode": "public",
            "record_case_results": True,
            "submission_source": "response",
        }
    )
    with pytest.raises(ale.ALEBenchEvaluationError, match="inconsistent") as error:
        scorer.score(task, AgentResponse(answer=ANSWER_SOURCE))
    assert error.value.case_evidence["expected_cases"] == 2


def test_official_compilation_error_keeps_its_verdict_without_claiming_execution(judge):
    task, observed = judge
    observed.verdict = "COMPILE_ERROR"
    observed.cases = ["COMPILE_ERROR", "COMPILE_ERROR"]
    scorer = ale.ALEBenchScorer()
    scorer.setup(
        {
            "evaluation_mode": "public",
            "record_case_results": True,
            "submission_source": "response",
        }
    )
    result = scorer.score(task, AgentResponse(answer=ANSWER_SOURCE))
    assert not result.correct
    assert result.metadata["judge_result"] == "COMPILE_ERROR"
    assert result.metadata["reported_case_count"] == 2
    assert "executed_case_count" not in result.metadata
