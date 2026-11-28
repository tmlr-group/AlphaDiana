"""Native evidence scoring and registered Apollo robotics scorers."""

from __future__ import annotations

from pathlib import Path

from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.native_episode import OFFICIAL_EXCLUSION_REASON
from alphadiana.scorer.registry import register_scorer

from alphadiana.harness.apollo.robotics import facade_attr
from alphadiana.harness.apollo.robotics.evidence import (
    OfficialExclusionEvidence,
    expected_episode,
    robodojo_boundary,
    verified_episode,
)

_ORIG_EXPECTED_EPISODE = expected_episode
_ORIG_VERIFIED_EPISODE = verified_episode


def unscored_score(response) -> ScoreResult:
    """Unscored result for an episode without a verified native outcome."""
    if response.metadata.get("robotics_outcome") == "protocol_error":
        return ScoreResult(
            correct=None,
            score=None,
            expected=True,
            predicted=None,
            rationale=(
                "Protocol error: the episode was refused or bound to another case "
                "or recipe; unscored. Its error is kept."
            ),
            metadata={"protocol_error": True},
        )
    return ScoreResult(
        correct=None,
        score=None,
        expected=True,
        predicted=None,
        rationale=(
            "Infrastructure-invalid robot episode: no verified native outcome; "
            "unscored and outside the success rate. Its runtime error is kept."
        ),
        metadata={
            "infra_invalid": True,
            "infra_reason": response.metadata.get("infra_reason"),
        },
    )


@register_scorer("apollo_robotics_episode")
class ApolloRoboticsScorer(Scorer):
    name = "apollo_robotics_episode"
    driver = "agent"

    def validate_task(self, task):
        resolve_expected = facade_attr(
            "expected_episode", expected_episode, _ORIG_EXPECTED_EPISODE
        )
        resolve_expected(task)

    @classmethod
    def _score_exclusion(cls, task, response, root):
        verify = facade_attr(
            "verified_episode", verified_episode, _ORIG_VERIFIED_EPISODE
        )
        try:
            verify(task, root, driver=cls.driver)
        except OfficialExclusionEvidence as exclusion:
            if (
                response.answer is not None
                or response.response_json.get("run_manifest_digest") != exclusion.digest
                or response.response_json.get("episode_id")
                != exclusion.readback.projection.episode_id
            ):
                raise ValueError(
                    "Apollo response differs from the verified exclusion"
                ) from exclusion
            return ScoreResult(
                correct=None,
                score=None,
                expected=True,
                predicted=None,
                rationale=(
                    "Official RoboDojo support-arm instability exclusion: unscored "
                    "and outside the success-rate denominator."
                ),
                metadata={
                    "native_official_exclusion": True,
                    "native_success": exclusion.native.get("native_success"),
                    "native_score": exclusion.native.get("score"),
                    "run_manifest_digest": exclusion.digest,
                },
            )
        raise ValueError("A claimed exclusion has a VALID scored native outcome")

    @classmethod
    def _score(cls, task, response, root):
        if response.finish_reason == OFFICIAL_EXCLUSION_REASON:
            return cls._score_exclusion(task, response, root)
        verify = facade_attr(
            "verified_episode", verified_episode, _ORIG_VERIFIED_EPISODE
        )
        readback, digest = verify(task, root, driver=cls.driver)
        projection = readback.projection
        if (
            type(response.answer) is not bool
            or response.answer != projection.correct
            or response.response_json.get("run_manifest_digest") != digest
            or response.response_json.get("episode_id") != projection.episode_id
        ):
            raise ValueError("Apollo response differs from verified native evidence")
        robodojo = robodojo_boundary(readback)
        native = robodojo.get("native_outcome") or {}
        graded = native.get("native_score")
        if not (type(graded) in (int, float) and 0 <= graded <= 1):
            graded = None
        return ScoreResult(
            correct=projection.correct,
            # The official tiered score when the worker recorded one, else success.
            score=float(projection.correct) if graded is None else float(graded),
            expected=True,
            predicted=projection.correct,
            rationale="Verified Apollo native robot episode",
            metadata={
                "native_success": projection.correct,
                "policy_steps": projection.policy_steps,
                "run_manifest_digest": digest,
                "score_source": (
                    "success_fallback" if graded is None else "native_graded"
                ),
                "native_score": graded,
                **{
                    name: native.get(name)
                    for name in (
                        "native_score_raw",
                        "score_tiers_completed",
                        "score_tiers",
                        "native_score_error",
                    )
                },
                "process_metrics": robodojo.get("process_metrics"),
            },
        )

    def score(self, task, response):
        reference = response.artifact_manifest.get("files", {}).get(
            "apollo_execution/episode_plan.json"
        )
        if not isinstance(reference, str):
            raise ValueError("Missing Apollo native episode plan")
        base = Path(response.metadata["artifact_root"]).resolve()
        path = (base / reference).resolve()
        if Path(reference).is_absolute() or not path.is_relative_to(base):
            raise ValueError("Apollo evidence reference escapes the artifact directory")
        return self._score(task, response, path.parent)

    def rescore(self, task, response, *, artifacts):
        if response.answer is None and response.finish_reason != (
            OFFICIAL_EXCLUSION_REASON
        ):
            # The record keeps its error; rescoring never turns an episode
            # without verified evidence into a measured failure.
            return unscored_score(response)
        matches = [
            r
            for r in artifacts.records()
            if r["task_id"] == task.task_id
            and r.get("metadata", {}).get("apollo_execution_id")
            == response.metadata.get("apollo_execution_id")
        ]
        if len(matches) != 1:
            raise ValueError("Cannot identify the saved Apollo execution")
        path = artifacts.file(matches[0], "apollo_execution/episode_plan.json")
        if path is None:
            raise ValueError("Missing saved Apollo episode plan")
        return self._score(task, response, path.parent)


@register_scorer("apollo_direct_vla_episode")
class ApolloDirectVLAScorer(ApolloRoboticsScorer):
    name = "apollo_direct_vla_episode"
    driver = "direct"


@register_scorer("apollo_robotics_replay_episode")
class ApolloRoboticsReplayScorer(ApolloRoboticsScorer):
    name = "apollo_robotics_replay_episode"
    driver = "replay"
