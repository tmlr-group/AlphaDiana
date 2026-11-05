"""Pinned EvoX task loading and agent-facing public projection."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.components import register_benchmark

from .catalog import CANDIDATE_INPUT_CONTRACT, load_catalog_task, validate_native_task

NAME = "evox_native"


@register_benchmark(NAME)
class EvoXNativeBenchmark(Benchmark):
    """Expose public prompts and seeds while retaining private scorer bindings."""

    name = NAME
    requires_serial_execution = True

    @classmethod
    def validate_experiment_config(cls, config):
        errors = super().validate_experiment_config(config)
        if config.scorer_name != NAME:
            errors.append("benchmark 'evox_native' requires scorer 'evox_native'")
        return errors

    def load_tasks(self, config):
        if not isinstance(config, Mapping):
            raise ValueError("Native benchmark configuration must be a mapping")
        fields = set(config)
        if fields == {"task", "authority"}:
            task = validate_native_task(config["task"], config["authority"])
        elif fields == {"catalog", "task_id", "authority"}:
            task = load_catalog_task(
                config["catalog"], config["task_id"], config["authority"]
            )
        else:
            raise ValueError(
                "Native benchmark requires exactly task/authority or catalog/task_id/authority; "
                "these configuration forms cannot be combined"
            )
        seed = Path(task["seed_file"]).read_text(encoding="utf-8")
        prompt = (
            task["public_prompt"]
            + "\n\nSeed program:\n```python\n"
            + seed
            + "\n```\n\nFixed candidate input contract:\n"
            + CANDIDATE_INPUT_CONTRACT
        )
        return [
            BenchmarkTask(
                task_id="evox_" + task["id"],
                problem=prompt,
                ground_truth="<protected original EvoX evaluator>",
                metadata={"native_task": task},
            )
        ]

    def public_task(self, task):
        """Only explicitly public task text crosses the untrusted harness boundary."""
        spec = task.metadata["native_task"]
        public = {
            "interface": spec.get(
                "interface", "Preserve the seed program's public interface"
            ),
            "dependency_requirements": spec.get("dependency_requirements", []),
            "public_helpers": sorted(spec.get("helper_files", {})),
            "output": "complete Python source without Markdown fences",
        }
        return BenchmarkTask(
            task_id=task.task_id,
            problem=task.problem
            + "\n\nPublic execution contract: "
            + json.dumps(public, sort_keys=True),
            ground_truth=None,
            # Training capture needs dispatch identity, not private scorer bindings.
            metadata={
                key: task.metadata[key]
                for key in ("sample_index", "execution_id")
                if key in task.metadata
            },
        )

    def default_scorer(self):
        return NAME
