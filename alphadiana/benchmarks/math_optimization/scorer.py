"""Persist raw optimization metrics; the legacy scalar is completion only."""

from __future__ import annotations
import math

from alphadiana.workflows.components import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult
from .evaluate import loads, VERSION

METRICS = {
    "non_obtuse_mesh": {
        "obtuse_triangles",
        "total_angle_excess_degrees",
        "max_angle_degrees",
        "added_points",
    },
    "robot_routing": {
        "vertex_conflicts",
        "edge_swaps",
        "conflicting_robots",
        "makespan",
        "total_arrival_time",
    },
}


def validate_report(report, manifest):
    if not isinstance(report, dict) or set(report) != {
        "schema_version",
        "task",
        "cases",
        "completed",
    }:
        raise ValueError("invalid math report fields")
    task = manifest["task"]
    if report["schema_version"] != VERSION or report["task"] != task:
        raise ValueError("math report does not match task/version")
    cases = report["cases"]
    if (
        not isinstance(cases, list)
        or not cases
        or any(not isinstance(r, dict) for r in cases)
        or [r.get("case_id") for r in cases] != manifest["case_ids"]
    ):
        raise ValueError("math report must contain the exact expected cases in order")
    if type(report["completed"]) is not bool:
        raise ValueError("completed must be boolean")
    for case in cases:
        if set(case) != {"case_id", "valid", "completed", "metrics", "error"}:
            raise ValueError("invalid case report fields")
        if type(case["valid"]) is not bool or type(case["completed"]) is not bool:
            raise ValueError("case statuses must be boolean")
        if not case["valid"]:
            if (
                case["completed"]
                or case["metrics"] is not None
                or not isinstance(case["error"], str)
                or not case["error"]
            ):
                raise ValueError("invalid cases must have an error and absent metrics")
            continue
        metrics = case["metrics"]
        if (
            not isinstance(metrics, dict)
            or set(metrics) != METRICS[task]
            or case["error"] is not None
        ):
            raise ValueError("missing or unexpected raw metrics")
        for key, value in metrics.items():
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("metrics must be finite and non-negative")
            if not key.endswith("_degrees") and type(value) is not int:
                raise ValueError("count and timestep metrics must be integers")
        complete = (
            metrics["obtuse_triangles"] == 0
            if task == "non_obtuse_mesh"
            else metrics["vertex_conflicts"] == 0 and metrics["edge_swaps"] == 0
        )
        if case["completed"] != complete:
            raise ValueError("completion disagrees with measured constraints")
    if report["completed"] != all(c["completed"] for c in cases):
        raise ValueError("suite completion disagrees with cases")
    return report


@register_scorer("math_optimization")
class MathOptimizationScorer(Scorer):
    requires_environment = True

    @property
    def name(self):
        return "math_optimization"

    def score(self, task, response):
        # A missing report is infrastructure failure, never a measured zero.
        if not response.answer:
            raise ValueError("math verifier produced no metrics report")
        report = validate_report(
            loads(str(response.answer)), task.metadata["math_manifest"]
        )
        return ScoreResult(
            correct=report["completed"],
            score=float(report["completed"]),
            expected="all cases completed",
            predicted=report["completed"],
            rationale="Binary completion compatibility field; no optimization overall score.",
            metadata={
                "score_semantics": "completion_only",
                "optimization_score": None,
                "math_optimization": report,
            },
        )

    def rescore(self, task, response, *, artifacts):
        from dataclasses import replace
        from alphadiana.benchmarks.terminal_bench2.replay import VerifierReplay

        result, snapshot = VerifierReplay().run(
            task, output_dir=artifacts.path.parent / "verifier_replays"
        )
        score = self.score(task, replace(response, answer=result.reward))
        score.metadata.update(
            verifier_snapshot=snapshot, verifier_status=result.status, replayed=True
        )
        return score
