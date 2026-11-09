"""Synthetic native outcomes distinguish measured failure from missing evidence."""

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.scorer.native_episode import NativeEpisodeScorer


@pytest.fixture
def native_case():
    task = BenchmarkTask(
        "synthetic-native-task",
        "Synthetic fixture, not a simulator capture",
        True,
        {
            "robotics": {
                "benchmark": "liberopro",
                "suite": "libero_10_task",
                "task_name": "synthetic_task",
                "seed": 7,
                "episode_index": 0,
                "horizon": 10,
            }
        },
    )
    result = {
        "schema_version": 2,
        "benchmark": "liberopro",
        "suite": "libero_10_task",
        "task_name": "synthetic_task",
        "episode_index": 0,
        "seed": 7,
        "completed": True,
        "success": True,
        "stop_reason": "native_success",
        "action_count": 3,
        "inference_count": 1,
    }
    return task, AgentResponse(answer=True, response_json=result)


@pytest.mark.parametrize("success", [True, False])
def test_completed_native_success_and_failure_are_both_scored(native_case, success):
    task, response = native_case
    response.answer = success
    response.response_json.update(
        success=success,
        stop_reason="native_success" if success else "horizon",
        action_count=3 if success else 10,
    )
    score = NativeEpisodeScorer().score(task, response)
    assert score.correct is success
    assert score.predicted is success
    assert score.score == float(success)
    assert score.metadata["native_success"] is success


@pytest.mark.parametrize(
    "change,match",
    [
        ({"schema_version": 1}, "supported"),
        ({"schema_version": True}, "supported"),
        ({"schema_version": 2.0}, "supported"),
        ({"suite": "libero_10_swap"}, "suite"),
        ({"benchmark": "robocasa"}, "benchmark"),
        ({"task_name": "another_task"}, "task_name"),
        ({"episode_index": 1}, "episode_index"),
        ({"episode_index": False}, "episode_index"),
        ({"episode_index": 0.0}, "episode_index"),
        ({"seed": 8}, "seed"),
        ({"seed": 7.0}, "seed"),
        ({"completed": False}, "incomplete"),
        ({"completed": 1}, "incomplete"),
        ({"error": "synthetic environment reset failure"}, "runtime failure"),
        ({"success": None}, "observed boolean"),
        ({"success": 1}, "observed boolean"),
        ({"success": False}, "matching the response"),
        ({"stop_reason": "horizon"}, "stop reason"),
        ({"action_count": True}, "action_count"),
        ({"action_count": 0}, "horizon"),
        ({"action_count": 11}, "horizon"),
        ({"action_count": 2.5}, "action_count"),
        ({"inference_count": 0}, "policy inference"),
        ({"inference_count": -1}, "inference_count"),
        ({"inference_count": True}, "inference_count"),
    ],
)
def test_invalid_native_result_is_rejected_not_scored_zero(native_case, change, match):
    task, response = native_case
    response.response_json.update(change)
    with pytest.raises(ValueError, match=match):
        NativeEpisodeScorer().score(task, response)


@pytest.mark.parametrize("payload", [None, [], {}, "synthetic malformed result"])
def test_missing_or_malformed_native_result_is_rejected(native_case, payload):
    task, response = native_case
    response.response_json = payload
    with pytest.raises(ValueError, match="supported"):
        NativeEpisodeScorer().score(task, response)


def test_early_unsuccessful_stop_is_incomplete(native_case):
    task, response = native_case
    response.answer = False
    response.response_json.update(success=False, stop_reason="horizon", action_count=9)
    with pytest.raises(ValueError, match="early stop is incomplete"):
        NativeEpisodeScorer().score(task, response)


@pytest.mark.parametrize("answer", [None, 1, "true"])
def test_response_answer_cannot_coerce_native_success(native_case, answer):
    task, response = native_case
    response.answer = answer
    with pytest.raises(ValueError, match="observed boolean"):
        NativeEpisodeScorer().score(task, response)


@pytest.mark.parametrize(
    "key,value", [("initial_state_start", 2), ("extra_episode_steps", 1000)]
)
def test_explicit_protocol_identity_cannot_be_scored_as_default(
    native_case, key, value
):
    task, response = native_case
    task.metadata["robotics"][key] = value
    with pytest.raises(ValueError, match=key):
        NativeEpisodeScorer().score(task, response)
    response.response_json[key] = value
    assert NativeEpisodeScorer().score(task, response).correct
    response.response_json[key] = float(value)
    with pytest.raises(ValueError, match=key):
        NativeEpisodeScorer().score(task, response)


def test_explicit_source_revision_is_bound_on_native_rescore(native_case):
    task, response = native_case
    revision = "921c9a5736a8d0ea5589657898aadcfa55a6a195"
    task.metadata["robotics"]["source_revision"] = revision
    with pytest.raises(ValueError, match="source_revision"):
        NativeEpisodeScorer().score(task, response)
    response.response_json["source_revision"] = revision
    assert NativeEpisodeScorer().score(task, response).correct
    response.response_json["source_revision"] = (
        "b4684e6ee37d377cc392e98302a6b916d588b415"
    )
    with pytest.raises(ValueError, match="source_revision"):
        NativeEpisodeScorer().score(task, response)
