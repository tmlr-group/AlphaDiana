"""Run immutable reviewed task cases through Diana's existing runner and scorer."""

from __future__ import annotations

import base64

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import register_benchmark
from alphadiana.review.workspace import ReviewWorkspace


@register_benchmark("review_cases")
class ReviewCasesBenchmark(Benchmark):
    name = "review_cases"

    @classmethod
    def validate_experiment_config(cls, config):
        try:
            cases = cls().load_tasks(config.benchmark_config)
            frozen = ReviewWorkspace(config.benchmark_config["results_dir"]).frozen(
                config.benchmark_config["freeze_id"], scoring=True
            )
            if any(
                case["scorer_config"] != config.scorer_config
                for case in frozen["cases"]
            ):
                return ["review_cases must use the exact frozen scorer_config"]
            if any(
                task.metadata["review_scorer"] != config.scorer_name for task in cases
            ):
                return ["review_cases must use the frozen scorer_name"]
        except (ValueError, OSError, KeyError) as exc:
            return [str(exc)]
        return []

    def load_tasks(self, config):
        if not isinstance(config, dict) or set(config) != {"results_dir", "freeze_id"}:
            raise ValueError("review_cases requires results_dir and freeze_id")
        frozen = ReviewWorkspace(config["results_dir"]).frozen(
            config["freeze_id"], scoring=True
        )
        return [
            BenchmarkTask(
                task_id=case["id"],
                problem=case["problem"],
                ground_truth=case["ground_truth"],
                metadata={
                    **case["task_metadata"],
                    "review_freeze": config["freeze_id"],
                    "review_case_version": case["version"],
                    "review_scorer": case["scorer_name"],
                },
                attachments={
                    name: base64.b64decode(content, validate=True)
                    for name, content in case["attachments"].items()
                },
            )
            for case in frozen["cases"]
        ]

    def public_task(self, task):
        return public_text_task(task)
