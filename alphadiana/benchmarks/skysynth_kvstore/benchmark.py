"""Load frozen SkySynth-format tasks without exposing evaluator-private sources."""

from __future__ import annotations

import copy
import hashlib
import re
from pathlib import Path

from alphadiana.audit.kvstore import _relative
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark


def read_input(root: Path, name: str) -> str:
    _relative(name)
    path = root / name
    if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
        raise ValueError(f"Task input must be a regular file without symlinks: {name}")
    if path.stat().st_size > 1024 * 1024:
        raise ValueError(f"Task input exceeds 1 MiB: {name}")
    return path.read_text(encoding="utf-8")


@register_benchmark("skysynth_kvstore")
class KvstoreBenchmark(Benchmark):
    name = "skysynth_kvstore"

    @classmethod
    def validate_experiment_config(cls, config):
        errors = super().validate_experiment_config(config)
        if config.scorer_name != "skysynth_kvstore":
            errors.append("skysynth_kvstore requires its original-test scorer")
        if config.agent_config.get("output_files") != ["candidate.cc"]:
            errors.append("KV solver agent.config.output_files must be [candidate.cc]")
        return errors

    def load_tasks(self, config):
        if (
            set(config) - {"tasks"}
            or not isinstance(config.get("tasks"), list)
            or not config["tasks"]
        ):
            raise ValueError("skysynth_kvstore requires a nonempty tasks list")
        tasks = []
        ids = set()
        for item in config["tasks"]:
            if not isinstance(item, dict) or set(item) - {
                "id",
                "root",
                "initial_tests",
                "initial_candidate",
            }:
                raise ValueError("Unsupported KV task fields")
            task_id = item.get("id")
            if (
                not isinstance(task_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id)
                or task_id in ids
            ):
                raise ValueError("KV task IDs must be unique safe names")
            ids.add(task_id)
            tests = item.get("initial_tests")
            if (
                not isinstance(tests, list)
                or not tests
                or len(set(tests)) != len(tests)
            ):
                raise ValueError("initial_tests must be a nonempty unique list")
            for test in tests:
                _relative(test)
                if "/" in test or not test.endswith(".cc"):
                    raise ValueError("initial_tests must contain C++ test filenames")
            root = Path(item["root"]).expanduser().absolute()
            names = [
                "task.md",
                "spec/requirements.json",
                "evaluator/kvstore_interface.h",
                "evaluator/reference_kvstore.cc",
                "evaluator/tests/test.sh",
                *("evaluator/tests/" + t for t in tests),
            ]
            inputs = {name: read_input(root, name) for name in names}
            public = {
                n: c.encode()
                for n, c in inputs.items()
                if n != "evaluator/reference_kvstore.cc"
            }
            if item.get("initial_candidate"):
                candidate = Path(item["initial_candidate"]).expanduser().absolute()
                public["initial_candidate.cc"] = read_input(
                    candidate.parent, candidate.name
                ).encode()
            problem = (
                "Implement the task in attachments/task.md using attachments/spec/requirements.json "
                "and attachments/evaluator/kvstore_interface.h. Produce candidate.cc at workspace root. "
                "Diana runs the original tests in a separate verifier; this session has no C++ compiler."
            )
            if item.get("initial_candidate"):
                problem = (
                    "For this initial evaluation, your only job is to copy the supplied implementation exactly. "
                    "Run `cp attachments/initial_candidate.cc candidate.cc`, then finish. "
                    "Do not explore, compile, test, rewrite or repair it in this session. "
                    "Diana runs the original tests and a separate audit after this copy. "
                    "The task contract remains available under attachments/ for subsequent stages."
                )
            task = BenchmarkTask(
                task_id,
                problem,
                None,
                metadata={
                    "kvstore_inputs": inputs,
                    "kvstore_initial_tests": list(tests),
                    "kvstore_input_digests": {
                        n: hashlib.sha256(c.encode()).hexdigest()
                        for n, c in inputs.items()
                    },
                },
                attachments=public,
            )
            tasks.append(task)
        return tasks

    def public_task(self, task):
        return BenchmarkTask(
            task.task_id,
            task.problem,
            None,
            metadata={
                k: copy.deepcopy(v)
                for k, v in task.metadata.items()
                if not k.startswith("kvstore_")
            },
            attachments=dict(task.attachments),
        )

    def default_scorer(self):
        return "skysynth_kvstore"
