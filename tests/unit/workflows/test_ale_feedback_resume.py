"""Offline continuation of a verified public ALE prefix into the final audit."""

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.ale import ale_bench as ale
from alphadiana.harness.base import AgentResponse
from alphadiana.workflows.ale_feedback import ALEFeedback
from tests.unit.workflows.test_ale_feedback import protocol as protocol


def prefix_for(protocol):
    prefix = {"task_id": protocol.task.task_id, "rounds": [], "sources": {}}
    for number in range(1, 5):
        round_record = {
            "round": number,
            "finish_reason": "stop",
            "token_usage": {"completion_tokens": number * 10},
            "wall_time_sec": number,
        }
        if number == 1:
            round_record["outcome"] = "no_submission"
        else:
            source = protocol.sources[number - 1]
            source_hash = hashlib.sha256(source.encode()).hexdigest()
            round_record["source_sha256"] = source_hash
            round_record["public"] = {
                "evaluation_mode": "public",
                "absolute_score": protocol.scores[number - 1],
                "judge_result": "ACCEPTED",
                "allow_score_non_ac": False,
                "score_type": "maximize",
                "public_seed_count": 50,
                "reported_case_count": 50,
                "source_sha256": source_hash,
                "case_results": [
                    # The serialized/canonical production input can have a
                    # different key insertion order than the live Python dict.
                    {
                        "absolute_score": 1,
                        "message": f"fixture-round-{number}",
                        "verdict": "ACCEPTED",
                    }
                    for _ in range(50)
                ],
            }
            prefix["sources"][str(number)] = source
        prefix["rounds"].append(round_record)
    return prefix


def resume_config(protocol, prefix):
    return replace(
        protocol.config,
        benchmark_config={
            **protocol.config.benchmark_config,
            "problem_ids": ["ahc002"],
        },
        ale_feedback={**protocol.config.ale_feedback, "resume_prefix": prefix},
    )


def test_resume_only_launches_round_five_and_audits_the_earliest_tied_best(protocol):
    prefix = prefix_for(protocol)
    feedback = ALEFeedback(resume_config(protocol, prefix))
    requests = []
    progress = []

    def record_progress(phase, **fields):
        progress.append({"phase": phase, **fields})

    class Agent:
        def _solve(self, task, *, retained_workspace):
            assert progress[-1] == {
                "phase": "solver", "current_round": 5, "total_rounds": 5,
                "completed_rounds": 4, "completed_public_rounds": 3,
            }
            requests.append(task)
            path = retained_workspace / "solution.cpp"
            assert path.read_bytes() == protocol.sources[3].encode()
            path.write_bytes(protocol.sources[4].encode())
            return AgentResponse(
                answer="",
                finish_reason="completed",
                wall_time_sec=5,
                token_usage={"completion_tokens": 50},
            )

    response = feedback.solve(
        Agent(), protocol.task, ale.ALEBenchBenchmark().public_task(protocol.task),
        progress=SimpleNamespace(update=record_progress),
    )
    assert len(requests) == 1 and requests[0].attachments == {}
    prompt = requests[0].problem
    assert "protected-answer-marker" not in prompt and "fixture-round-3" not in prompt
    exact_feedback = {
        "verdict": "ACCEPTED",
        "absolute_score": 1,
        "message": "fixture-round-4",
    }
    assert prompt.endswith(json.dumps([exact_feedback] * 50, ensure_ascii=False))
    assert protocol.public_calls == [protocol.sources[4]]
    assert protocol.private_calls == []
    report = response.metadata["ale_feedback"]
    assert report["rounds"][:4] == prefix["rounds"] and report["resumed_rounds"] == 4
    assert report["selected_round"] == 2 and len(report["rounds"]) == 5
    assert (
        response.answer
        == response.workspace_file_contents["solution.cpp"]
        == protocol.sources[1]
    )
    assert (
        response.token_usage == {"completion_tokens": 150}
        and response.wall_time_sec == 15
    )
    assert set(response.workspace_file_contents) == {
        "solution.cpp",
        *(f"round-{n}/solution.cpp" for n in range(2, 6)),
    }

    final = ale.ALEBenchScorer()
    final.setup(protocol.config.scorer_config)
    assert feedback.score_final(final, protocol.task, response).score == 1234
    assert protocol.private_calls == [protocol.sources[1]]
    assert protocol.closed_sessions == 2


@pytest.mark.parametrize(
    "bad",
    [
        "foreign",
        "missing-source",
        "extra-source",
        "changed-source",
        "private",
        "miss-case",
        "wrong-count",
        "internal-error",
        "foreign-score",
        "reordered",
        "bad-tokens",
        "all-rounds",
        "wrong-public-digest",
        "non-complete",
    ],
)
def test_rejects_unverified_prefix_before_solving(protocol, bad):
    prefix = prefix_for(protocol)
    entry = prefix["rounds"][3]
    public = entry["public"]
    if bad == "foreign":
        prefix["task_id"] = "ale_bench_outside"
    elif bad == "missing-source":
        del prefix["sources"]["4"]
    elif bad == "extra-source":
        prefix["sources"]["1"] = protocol.sources[0]
    elif bad == "changed-source":
        prefix["sources"]["4"] += "// A different program"
    elif bad == "private":
        public["evaluation_mode"] = "private"
    elif bad == "miss-case":
        public["case_results"].pop()
    elif bad == "wrong-count":
        public["reported_case_count"] = 49
    elif bad == "internal-error":
        public["case_results"][0]["verdict"] = "INTERNAL_ERROR"
    elif bad == "foreign-score":
        public["judge_result"] = "SOMETHING_ELSE"
    elif bad == "reordered":
        entry["round"] = 3
    elif bad == "bad-tokens":
        entry["token_usage"]["completion_tokens"] = -1
    elif bad == "all-rounds":
        prefix["rounds"].append({**entry, "round": 5})
    elif bad == "wrong-public-digest":
        public["source_sha256"] = "0" * 64
    else:
        entry["finish_reason"] = "timeout"

    with pytest.raises(ValueError, match="resume_prefix"):
        ALEFeedback(resume_config(protocol, prefix))
    assert (
        protocol.bridge_requests
        == protocol.public_calls
        == protocol.private_calls
        == []
    )


def test_rejects_resume_for_incompatible_live_task_before_solving(protocol):
    feedback = ALEFeedback(resume_config(protocol, prefix_for(protocol)))
    protocol.task.metadata["score_type"] = "minimize"
    with pytest.raises(ValueError, match="resume_prefix.*task"):
        feedback.solve(
            None, protocol.task, ale.ALEBenchBenchmark().public_task(protocol.task)
        )
    assert (
        protocol.bridge_requests
        == protocol.public_calls
        == protocol.private_calls
        == []
    )
