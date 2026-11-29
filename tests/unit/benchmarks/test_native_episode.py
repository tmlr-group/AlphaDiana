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


@pytest.fixture
def official_dojo_case():
    """An official-panel align_blocks episode and its three native outcomes."""
    from alphadiana.data_preprocess.robotics.protocols import robodojo_official
    from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import REVISION

    case = robodojo_official.case_spec(
        robodojo_official.TASK_NAMES.index("align_blocks"), 0, 0
    )
    assert case["task"] == "align_blocks"
    task = BenchmarkTask(
        "robodojo-official-exclusion",
        "Synthetic fixture, not a simulator capture",
        True,
        {
            "robotics": {
                "benchmark": "robodojo",
                "suite": "robodojo",
                "task_name": "align_blocks",
                "seed": 0,
                "episode_index": 0,
                "horizon": robodojo_official.TASK_HORIZONS["align_blocks"],
                "protocol": robodojo_official.PROTOCOL,
                "harness_revision": REVISION,
                "case": dict(case),
            }
        },
    )
    identity = {
        "schema_version": 2,
        "benchmark": "robodojo",
        "suite": "robodojo",
        "task_name": "align_blocks",
        "episode_index": 0,
        "seed": 0,
        "protocol": robodojo_official.PROTOCOL,
        "case": dict(case),
        "actual_case": dict(case),
        "action_count": 20,
        "inference_count": 3,
        "wall_seconds": 4.5,
    }
    measured_failure = {
        **identity,
        "completed": True,
        "success": False,
        "stop_reason": "native_terminal",
        "error": None,
        "native_outcome": {
            "status": "native_completed",
            "complete": True,
            "valid_for_success_rate": True,
            "native_success": False,
            "native_control_steps": 20,
            "native_step_limit": task.metadata["robotics"]["horizon"],
            "score": 0.2,
            "layout_id": case["layout_id"],
            "reason": "terminal",
            "metric_authority": "vla-evaluation-harness",
            "harness_revision": REVISION,
        },
    }
    exclusion = {
        **identity,
        "completed": False,
        "success": None,
        "stop_reason": "error",
        "error": "Native episode is incomplete or invalid; excluded from success rate",
        "native_outcome": {
            **measured_failure["native_outcome"],
            "status": "native_unstable_excluded",
            "native_unstable": True,
            "valid_for_success_rate": False,
        },
    }
    runtime_error = {
        **identity,
        "completed": False,
        "success": None,
        "stop_reason": "error",
        "error": "episode did not finalize before the batch ended",
        "evidence_path": None,
    }
    return task, measured_failure, exclusion, runtime_error


def _dojo_response(result, *, finish_reason=None, answer="unset"):
    response = AgentResponse(
        answer=result.get("success") if answer == "unset" else answer,
        response_json=dict(result),
        finish_reason=finish_reason
        if finish_reason is not None
        else result["stop_reason"],
    )
    return response


def test_official_exclusion_scores_as_unscored_outside_the_denominator(
    official_dojo_case,
):
    task, _, exclusion, _ = official_dojo_case
    response = _dojo_response(
        exclusion, finish_reason="native_unstable_excluded", answer=None
    )
    score = NativeEpisodeScorer().score(task, response)
    assert score.correct is None
    assert score.score is None
    assert score.predicted is None
    assert score.metadata["native_official_exclusion"] is True
    assert score.metadata["native_score"] == 0.2
    # Rescoring keeps the exclusion instead of converting it into anything else.
    rescored = NativeEpisodeScorer().rescore(task, response, artifacts=None)
    assert (rescored.correct, rescored.score) == (None, None)
    assert rescored.metadata["native_official_exclusion"] is True


def test_exclusion_failure_and_runtime_error_stay_distinguishable(official_dojo_case):
    task, measured_failure, exclusion, runtime_error = official_dojo_case
    scorer = NativeEpisodeScorer()

    failure = scorer.score(task, _dojo_response(measured_failure, answer=False))
    assert (failure.correct, failure.score) == (False, 0.2)
    assert failure.metadata["stop_reason"] == "native_terminal"

    excluded = scorer.score(
        task,
        _dojo_response(
            exclusion, finish_reason="native_unstable_excluded", answer=None
        ),
    )
    assert (excluded.correct, excluded.score) == (None, None)
    assert excluded.metadata["native_official_exclusion"] is True

    errored = scorer.rescore(
        task, _dojo_response(runtime_error, answer=None), artifacts=None
    )
    # An incomplete episode is infrastructure-invalid: unscored, never a
    # measured failure, and still distinct from an official exclusion.
    assert (errored.correct, errored.score) == (None, None)
    assert errored.rationale.startswith("Native episode did not complete")
    assert errored.metadata == {"infra_invalid": True}
    assert "native_official_exclusion" not in errored.metadata


@pytest.mark.parametrize(
    "change,match",
    [
        (
            {"native_outcome": {"status": "native_completed"}},
            "incomplete or inconsistent",
        ),
        ({"native_outcome": None}, "incomplete or inconsistent"),
        ({"completed": True, "success": False}, "scored outcome"),
        ({"stop_reason": "native_terminal"}, "scored outcome"),
        ({"inference_count": 0}, "policy inference"),
        ({"action_count": 999}, "incomplete or inconsistent"),
        ({"case": None}, "scheduled case"),
        ({"protocol": "apollo_robodojo_panel60_v2"}, "scheduled case"),
    ],
)
def test_unverified_exclusion_claims_are_rejected(official_dojo_case, change, match):
    task, _, exclusion, _ = official_dojo_case
    response = _dojo_response(
        {**exclusion, **change}, finish_reason="native_unstable_excluded", answer=None
    )
    with pytest.raises(ValueError, match=match):
        NativeEpisodeScorer().score(task, response)


@pytest.mark.parametrize(
    "change",
    [
        {"native_unstable": False},
        {"valid_for_success_rate": True},
        {"complete": False},
        {"harness_revision": "edited"},
        {"native_step_limit": 199},
        {"native_control_steps": 19},
    ],
)
def test_inconsistent_native_exclusion_evidence_is_rejected(official_dojo_case, change):
    task, _, exclusion, _ = official_dojo_case
    result = {
        **exclusion,
        "native_outcome": {**exclusion["native_outcome"], **change},
    }
    response = _dojo_response(
        result, finish_reason="native_unstable_excluded", answer=None
    )
    with pytest.raises(ValueError, match="incomplete or inconsistent"):
        NativeEpisodeScorer().score(task, response)


def test_exclusion_is_refused_outside_the_official_panel(official_dojo_case):
    task, _, exclusion, _ = official_dojo_case
    response = _dojo_response(
        exclusion, finish_reason="native_unstable_excluded", answer=None
    )
    task.metadata["robotics"]["protocol"] = "apollo_robodojo_panel60_v2"
    with pytest.raises(ValueError, match="official RoboDojo panel"):
        NativeEpisodeScorer().score(task, response)
    task.metadata["robotics"]["protocol"] = response.response_json["protocol"]
    task.metadata["robotics"]["benchmark"] = "liberopro"
    response.response_json["benchmark"] = "liberopro"
    with pytest.raises(ValueError, match="RoboDojo outcome"):
        NativeEpisodeScorer().score(task, response)


@pytest.mark.parametrize(
    "protocol,accepted",
    [("robodojo_fast5x50_officialloop_v1", True), ("robodojo_fast10_v1", False)],
)
def test_fast_official_loop_keeps_the_official_exclusion_rule(
    official_dojo_case, protocol, accepted
):
    task, _, exclusion, _ = official_dojo_case
    response = _dojo_response(
        exclusion, finish_reason="native_unstable_excluded", answer=None
    )
    task.metadata["robotics"]["protocol"] = protocol
    response.response_json["protocol"] = protocol
    if accepted:
        score = NativeEpisodeScorer().score(task, response)
        assert (score.correct, score.score) == (None, None)
        assert score.metadata["native_official_exclusion"] is True
    else:
        # Fast counts support-arm instability as an ordinary result.
        with pytest.raises(ValueError, match="official RoboDojo panel"):
            NativeEpisodeScorer().score(task, response)
