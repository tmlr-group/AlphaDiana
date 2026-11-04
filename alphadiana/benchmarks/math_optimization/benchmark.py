"""Load exported math task packs using Diana's existing container contract."""

from __future__ import annotations
import hashlib
import json
from pathlib import Path

from alphadiana.benchmarks.terminal_bench2.benchmark import TerminalBench2Benchmark
from alphadiana.workflows.components import register_benchmark
from .evaluate import VERSION


@register_benchmark("math_optimization")
class MathOptimizationBenchmark(TerminalBench2Benchmark):
    name = "math_optimization"

    @staticmethod
    def _normalize_task_ids(raw_task_ids):
        task_ids = TerminalBench2Benchmark._normalize_task_ids(raw_task_ids)
        if task_ids is None:
            return None
        return {task_id.removeprefix("math_") for task_id in task_ids}

    def load_tasks(self, config):
        if config.get("harbor_task_index"):
            raise ValueError(
                "math_optimization requires local task packs, not Harbor indexing"
            )
        if not config.get("tasks_dir"):
            raise ValueError("set tasks_dir to an exported math task pack")
        tasks = super().load_tasks(config)
        if not tasks:
            raise ValueError("no math optimization tasks found")
        for task in tasks:
            root = Path(task.metadata["task_dir"])
            manifest = json.loads((root / "manifest.json").read_text())
            if manifest["schema_version"] != VERSION or manifest["task"] not in (
                "non_obtuse_mesh",
                "robot_routing",
            ):
                raise ValueError(f"unsupported math pack: {root}")
            digest = hashlib.sha256(
                (root / "tests/cases.json").read_bytes()
            ).hexdigest()
            if digest != manifest["cases_sha256"]:
                raise ValueError(f"math case set changed: {root}")
            task.task_id = f"math_{manifest['task']}"
            task.metadata["math_manifest"] = manifest
        return tasks

    def default_scorer(self):
        return "math_optimization"
