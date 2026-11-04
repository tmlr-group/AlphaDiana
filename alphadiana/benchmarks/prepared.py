"""Canonical prepared text datasets with evaluator-private answer bindings."""

from __future__ import annotations

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.components import register_benchmark


@register_benchmark("prepared")
class PreparedBenchmark(Benchmark):
    """Read prepared rows and retain the dataset's versioned grading policy."""

    name = "prepared"

    @classmethod
    def validate_experiment_config(cls, config) -> list[str]:
        if config.scorer_name != "prepared_answer":
            return ["prepared datasets require the prepared_answer scorer"]
        try:
            # Runner invokes this before agent setup. Environment predicates or
            # unsupported grader bindings must fail before acquiring a solver.
            cls().load_tasks(config.benchmark_config)
        except (ValueError, OSError) as exc:
            return [str(exc)]
        return []

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        from alphadiana.data_preprocess import read_prepared
        from alphadiana.scorer.formal.registry import require_offline_grader

        settings = dict(config)
        input_field = settings.pop("input_field", "statement")
        if input_field not in {"statement", "prompt"}:
            raise ValueError("prepared input_field must be statement or prompt")
        if set(settings) - {"dataset_name", "dataset_version", "root", "split"} or not settings.get("dataset_name"):
            raise ValueError("prepared requires dataset_name and declared prepared-data settings")
        tasks = []
        for example in read_prepared(**settings):
            grader = require_offline_grader(example.grader_id)
            protocol = getattr(grader, "protocol", None)
            if not isinstance(protocol, str) or not protocol:
                raise ValueError(f"prepared grader {example.grader_id!r} requires an explicit protocol")
            problem = getattr(example, input_field)
            if not problem.strip():
                raise ValueError(f"prepared task {example.task_uid!r} has an empty {input_field}")
            tasks.append(BenchmarkTask(
                task_id=example.task_uid,
                problem=problem,
                ground_truth=example.answer,
                metadata={
                    "grader_id": example.grader_id,
                    "grader_protocol": protocol,
                    "source_id": example.source_id,
                    "source_record_id": example.source_record_id,
                    "source_revision": example.source_revision,
                    "raw_digest": example.raw_digest,
                    "prepared_example": example.model_dump(mode="json"),
                },
            ))
        return tasks

    def default_scorer(self) -> str:
        return "prepared_answer"

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return BenchmarkTask(
            task_id=task.task_id,
            problem=task.problem,
            ground_truth=None,
            metadata={key: task.metadata[key] for key in ("sample_index", "execution_id") if key in task.metadata},
            attachments=dict(task.attachments),
        )
