"""Score a completed native simulator outcome; missing evidence is not failure."""

from alphadiana.engine.components import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult


def validate_episode_result(task, response) -> dict:
    result = response.response_json
    episode = task.metadata.get("robotics", {})
    if (
        not isinstance(result, dict)
        or type(result.get("schema_version")) is not int
        or result.get("schema_version") != 1
    ):
        raise ValueError("Missing supported native episode result")
    for key, expected in (
        ("task_id", task.task_id),
        ("benchmark", episode.get("benchmark")),
        ("task_name", episode.get("task_name")),
        ("episode_index", 0),
        ("seed", episode.get("seed")),
    ):
        if type(result.get(key)) is not type(expected) or result.get(key) != expected:
            raise ValueError(f"Native episode {key} does not match the scheduled task")
    if (
        result.get("completed") is not True
        or result.get("error")
        or result.get("cleanup_error")
    ):
        raise ValueError(
            "Native episode is incomplete or contains runtime/cleanup failure"
        )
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
