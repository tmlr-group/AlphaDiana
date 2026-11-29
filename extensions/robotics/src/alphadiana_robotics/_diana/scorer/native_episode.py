"""Score completed native episodes with their benchmark-owned outcome semantics."""

import math

from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

# Written by alphadiana.harness.direct_vla.worker (RESULT_SCHEMA_VERSION).
NATIVE_EPISODE_SCHEMA_VERSION = 2

# The official RoboDojo evaluator excludes support-arm instability episodes
# from the success-rate denominator; that exclusion is an outcome of its own,
# not a runtime error and not a measured failure.
OFFICIAL_EXCLUSION_REASON = "native_unstable_excluded"


def _validate_identity(episode, result) -> None:
    """Check every field that binds a native result to its scheduled task."""

    if (
        not isinstance(result, dict)
        or type(result.get("schema_version")) is not int
        or result.get("schema_version") != NATIVE_EPISODE_SCHEMA_VERSION
    ):
        raise ValueError("Missing supported native episode result")
    # LIBERO-Pro reuses task names across cells, so the suite is part of identity.
    for key in ("benchmark", "suite", "task_name", "seed", "episode_index"):
        expected = episode.get(key)
        if type(result.get(key)) is not type(expected) or result.get(key) != expected:
            raise ValueError(f"Native episode {key} does not match the scheduled task")
    for key in ("initial_state_start", "extra_episode_steps"):
        expected = episode.get(key, 0)
        actual = result.get(key, 0)
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(f"Native episode {key} does not match the scheduled task")
    if "source_revision" in episode or "source_revision" in result:
        expected, actual = episode.get("source_revision"), result.get("source_revision")
        if type(expected) is not str or type(actual) is not str or actual != expected:
            raise ValueError(
                "Native episode source_revision does not match the scheduled task"
            )


def validate_episode_result(task, response) -> dict:
    """Return the worker result if it is a completed episode of this exact task."""
    result = response.response_json
    episode = task.metadata.get("robotics", {})
    _validate_identity(episode, result)
    if result.get("completed") is not True or result.get("error"):
        raise ValueError("Native episode is incomplete or reports a runtime failure")
    success = result.get("success")
    if (
        type(success) is not bool
        or type(response.answer) is not bool
        or response.answer != success
    ):
        raise ValueError(
            "Native success must be an observed boolean matching the response"
        )
    robodojo = episode.get("benchmark") == "robodojo"
    expected_stop = (
        "native_terminal" if robodojo else "native_success" if success else "horizon"
    )
    if result.get("stop_reason") != expected_stop:
        raise ValueError("Native success and stop reason disagree")
    for key in ("action_count", "inference_count"):
        if type(result.get(key)) is not int or result[key] < 0:
            raise ValueError(f"Invalid native {key}")
    horizon = episode.get("horizon")
    if type(horizon) is not int or not 0 < result["action_count"] <= horizon:
        raise ValueError("Native action count is outside the scheduled horizon")
    if not robodojo and not success and result["action_count"] != horizon:
        raise ValueError("An early stop is incomplete, not a measured task failure")
    if result["inference_count"] < 1:
        raise ValueError("A scored Direct VLA episode requires policy inference")
    if robodojo:
        _validate_robodojo(episode, result)
    return result


def validate_official_exclusion(task, response) -> dict:
    """Return the result if it is a verified official RoboDojo exclusion.

    The official evaluator drops support-arm instability from its success-rate
    denominator. Such an episode never claims a scored outcome: its retained
    native outcome must carry the exclusion with the same authority fields a
    scored RoboDojo episode would, or the record stays a runtime error.
    """
    from alphadiana.data_preprocess.robotics.protocols import (
        robodojo_fast5x50,
        robodojo_official,
    )

    result = response.response_json
    episode = task.metadata.get("robotics", {})
    _validate_identity(episode, result)
    if episode.get("benchmark") != "robodojo":
        raise ValueError("An official exclusion is a RoboDojo outcome")
    # The Fast official-loop diagnostic scores official streams by the same rule.
    if episode.get("protocol") not in (
        robodojo_official.PROTOCOL,
        robodojo_fast5x50.PROTOCOL,
    ):
        raise ValueError("An official exclusion needs the official RoboDojo panel")
    if (
        result.get("completed") is True
        or result.get("success") is not None
        or response.answer is not None
        or result.get("stop_reason") != "error"
    ):
        raise ValueError("An official exclusion never claims a scored outcome")
    native = result.get("native_outcome")
    if not isinstance(native, dict) or (
        native.get("status") != OFFICIAL_EXCLUSION_REASON
        or native.get("native_unstable") is not True
        or native.get("complete") is not True
        or native.get("valid_for_success_rate") is not False
        or native.get("metric_authority") != "vla-evaluation-harness"
        or not isinstance(episode.get("harness_revision"), str)
        or native.get("harness_revision") != episode["harness_revision"]
        or type(native.get("native_success")) is not bool
        or type(native.get("native_control_steps")) is not int
        or native["native_control_steps"] != result.get("action_count")
        or type(result.get("action_count")) is not int
        or type(native.get("native_step_limit")) is not int
        or native["native_step_limit"] != episode.get("horizon")
    ):
        raise ValueError("Native RoboDojo outcome is incomplete or inconsistent")
    if result.get("protocol") != episode.get("protocol") or result.get(
        "case"
    ) != episode.get("case"):
        raise ValueError("Native RoboDojo result differs from the scheduled case")
    score = native.get("score")
    if type(score) not in (int, float) or not math.isfinite(score):
        raise ValueError("Native RoboDojo score must be finite")
    if type(result.get("inference_count")) is not int or result["inference_count"] < 1:
        raise ValueError("An excluded RoboDojo episode still ran policy inference")
    horizon = episode.get("horizon")
    if not 0 < result["action_count"] <= horizon:
        raise ValueError("Native action count is outside the scheduled horizon")
    _validate_case_layout(episode, result)
    return result


def _validate_robodojo(episode, result):
    """Keep raw native scores and the layout selected by the existing worker."""
    if result.get("protocol") != episode.get("protocol") or result.get(
        "case"
    ) != episode.get("case"):
        raise ValueError("Native RoboDojo result differs from the scheduled case")
    native = result.get("native_outcome")
    if not isinstance(native, dict) or (
        native.get("complete") is not True
        or native.get("status") != "native_completed"
        or native.get("valid_for_success_rate") is not True
        or native.get("metric_authority") != "vla-evaluation-harness"
        or not isinstance(episode.get("harness_revision"), str)
        or native.get("harness_revision") != episode["harness_revision"]
        or native.get("native_success") is not result["success"]
        or type(native.get("native_control_steps")) is not int
        or native["native_control_steps"] != result["action_count"]
        or type(native.get("native_step_limit")) is not int
        or native["native_step_limit"] != episode["horizon"]
    ):
        raise ValueError("Native RoboDojo outcome is incomplete or inconsistent")
    score = native.get("score")
    if type(score) not in (int, float) or not math.isfinite(score):
        raise ValueError("Native RoboDojo score must be finite")
    _validate_case_layout(episode, result)


def _validate_case_layout(episode, result):
    actual, expected = result.get("actual_case"), episode["case"]
    if not isinstance(actual, dict) or any(
        type(actual.get(key)) is not type(expected[key]) or actual[key] != expected[key]
        for key in (
            "case_id",
            "task",
            "runtime_task",
            "variant",
            "eval_seed",
            "policy_rng_seed",
            "simulator_initial_seed",
        )
    ):
        raise ValueError("Native RoboDojo layout identity differs from its case")
    if (
        type(actual.get("layout_id")) is not int
        or actual["layout_id"] < 0
        or type(actual.get("reset_seed")) is not int
        or actual["reset_seed"] != actual["layout_id"]
    ):
        raise ValueError("Native RoboDojo selected layout is invalid")
    from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10

    # A Fast case names one exact scene; a native replacement layout is not it.
    if (
        episode.get("protocol") == robodojo_fast10.PROTOCOL
        and actual["layout_id"] != expected["layout_id"]
    ):
        raise ValueError("Native RoboDojo replaced the Fast case's frozen layout")


def _excluded_score(result) -> ScoreResult:
    return ScoreResult(
        correct=None,
        score=None,
        expected=True,
        predicted=None,
        rationale=(
            "Official RoboDojo support-arm instability exclusion: unscored and "
            "outside the success-rate denominator."
        ),
        metadata={
            "native_official_exclusion": True,
            "native_success": result["native_outcome"]["native_success"],
            "action_count": result["action_count"],
            "inference_count": result["inference_count"],
            "stop_reason": result["stop_reason"],
            "native_score": result["native_outcome"]["score"],
        },
    )


@register_scorer("native_episode")
class NativeEpisodeScorer(Scorer):
    name = "native_episode"

    def rescore(self, task, response, *, artifacts) -> ScoreResult:
        """Keep an episode that never completed unscored.

        Its record keeps the runtime error. An incomplete episode is
        infrastructure-invalid, not a measured failure, so it never becomes
        ``correct=False``; only a record that claims an outcome is validated
        again. A verified official exclusion keeps its own unscored outcome.
        """
        if response.answer is None and (
            response.finish_reason == OFFICIAL_EXCLUSION_REASON
        ):
            return self.score(task, response)
        if response.answer is None:
            return ScoreResult(
                correct=None,
                score=None,
                expected=True,
                predicted=None,
                rationale=(
                    "Native episode did not complete: infrastructure-invalid and "
                    "unscored; its runtime error is kept."
                ),
                metadata={"infra_invalid": True},
            )
        return self.score(task, response)

    def score(self, task, response) -> ScoreResult:
        if response.finish_reason == OFFICIAL_EXCLUSION_REASON:
            result = validate_official_exclusion(task, response)
            return _excluded_score(result)
        result = validate_episode_result(task, response)
        return ScoreResult(
            correct=result["success"],
            score=(
                result["native_outcome"]["score"]
                if result["benchmark"] == "robodojo"
                else float(result["success"])
            ),
            expected=True,
            predicted=result["success"],
            rationale=f"Native simulator outcome: {result['stop_reason']}",
            metadata={
                "native_success": result["success"],
                "action_count": result["action_count"],
                "inference_count": result["inference_count"],
                "stop_reason": result["stop_reason"],
            },
        )
