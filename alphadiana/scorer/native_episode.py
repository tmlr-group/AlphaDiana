"""Score a completed native episode; an incomplete one is never a measured zero."""

from alphadiana.scorer.registry import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult

# Written by alphadiana.harness.direct_vla.worker (RESULT_SCHEMA_VERSION).
NATIVE_EPISODE_SCHEMA_VERSION = 2


def validate_episode_result(task, response) -> dict:
    """Return the worker result if it is a completed episode of this exact task."""
    result = response.response_json
    episode = task.metadata.get("robotics", {})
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
    expected_stop = "native_success" if success else "horizon"
    if result.get("stop_reason") != expected_stop:
        raise ValueError("Native success and stop reason disagree")
    for key in ("action_count", "inference_count"):
        if type(result.get(key)) is not int or result[key] < 0:
            raise ValueError(f"Invalid native {key}")
    horizon = episode.get("horizon")
    if type(horizon) is not int or not 0 < result["action_count"] <= horizon:
        raise ValueError("Native action count is outside the scheduled horizon")
    if not success and result["action_count"] != horizon:
        raise ValueError("An early stop is incomplete, not a measured task failure")
    if result["inference_count"] < 1:
        raise ValueError("A scored Direct VLA episode requires policy inference")
    return result


@register_scorer("native_episode")
class NativeEpisodeScorer(Scorer):
    name = "native_episode"

    def rescore(self, task, response, *, artifacts) -> ScoreResult:
        """Give no credit to an episode that never completed.

        Its record keeps the runtime error, so it stays unscored; only a
        record that claims an outcome is validated again.
        """
        if response.answer is None:
            return ScoreResult(
                correct=False,
                score=0.0,
                expected=True,
                predicted=None,
                rationale="Native episode did not complete; its runtime error is kept.",
            )
        return self.score(task, response)

    def score(self, task, response) -> ScoreResult:
        result = validate_episode_result(task, response)
        return ScoreResult(
            correct=result["success"],
            score=float(result["success"]),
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
