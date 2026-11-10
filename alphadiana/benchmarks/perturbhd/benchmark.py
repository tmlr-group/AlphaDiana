"""PerturbHD registration stays importable without optional scientific packages."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark


@register_benchmark("perturbhd")
class PerturbHDBenchmark(Benchmark):
    name = "perturbhd"

    @classmethod
    def validate_experiment_config(cls, config):
        from alphadiana.bio.manifest import task_context

        errors = []
        if config.scorer_name != "perturbhd":
            errors.append("PerturbHD requires its perturbhd scorer")
        try:
            tasks = cls().load_tasks(config.benchmark_config)
            previous = Path(config.output_dir) / config.run_id / "run_manifest.json"
            if previous.is_file():
                saved = json.loads(previous.read_text())
                current_sha = config.benchmark_config["manifest"]["sha256"]
                recorded = saved.get("task_metadata_by_id", {})
                if saved.get("benchmark_name") != "perturbhd" or any(
                    value.get("bio_manifest", {}).get("sha256") != current_sha
                    for value in recorded.values()
                ):
                    errors.append(
                        "PerturbHD manifest changed; use a new run_id instead of reusing cached scores"
                    )
            contexts = [task_context(t) for t in tasks]
            if any(c.entry.evaluator.kind == "protected" for c in contexts) and (
                config.num_samples != 1 or config.task_retries != 0 or config.redo_all
            ):
                errors.append(
                    "protected PerturbHD uses one sample, no retries and no redo; retain its test-once ledger"
                )
        except (ValueError, OSError, KeyError) as exc:
            errors.append(str(exc))
        return errors

    def load_tasks(self, config):
        from alphadiana.bio.score_artifact import BoundFile
        from alphadiana.bio.manifest import load_contexts

        if set(config) != {"manifest"}:
            raise ValueError("PerturbHD benchmark requires one hash-bound manifest")
        try:
            binding = BoundFile.model_validate_json(json.dumps(config["manifest"]))
        except (ValueError, TypeError):
            raise ValueError("invalid bound Bio manifest reference") from None
        path = (Path.cwd() / binding.path).resolve()
        binding = binding.model_copy(update={"path": str(path)})
        return [
            BenchmarkTask(
                task_id=c.entry.public.unit_id,
                problem=json.dumps(
                    {
                        "task": c.entry.public.model_dump(mode="json"),
                        "answer_protocol": "bio.candidate_scores.v1",
                        "instruction": "Return one finite score for every ordered candidate/target pair; larger means more positive effect.",
                    }
                ),
                ground_truth="bio-answer:" + c.entry.public.digest,
                metadata={
                    "category": c.entry.public.cell_context,
                    "bio_manifest": binding.model_dump(mode="json"),
                },
            )
            for c in load_contexts(binding, Path("/"))
        ]

    def default_scorer(self):
        return "perturbhd"

    def public_task(self, task):
        return BenchmarkTask(
            task.task_id,
            task.problem,
            None,
            {
                k: task.metadata[k]
                for k in ("sample_index", "execution_id")
                if k in task.metadata
            },
            dict(task.attachments),
        )
