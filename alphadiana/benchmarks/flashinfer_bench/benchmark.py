"""One FlashInfer definition per Direct task; workloads remain verifier-private."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import register_benchmark
from alphadiana.data_preprocess.flashinfer import (
    digest,
    read_manifest,
    select_definitions,
    verify_selected_blobs,
)

PROMPT_VERSION = "flashinfer-direct-v1"
SYSTEM_PROMPT = (
    "Implement the requested GPU kernel. Return only one complete Python source file."
)


@register_benchmark("flashinfer_bench")
class FlashInferBenchmark(Benchmark):
    name = "flashinfer_bench"
    # Direct requests may overlap; the scorer serializes official GPU evaluation.
    requires_serial_execution = False

    @classmethod
    def validate_experiment_config(cls, config) -> list[str]:
        errors = super().validate_experiment_config(config)
        if config.agent_name != "direct_llm" or config.num_samples != 1:
            errors.append(
                "FlashInfer initial baseline requires direct_llm and num_samples=1"
            )
        if config.scorer_name != "flashinfer_bench":
            errors.append("FlashInfer requires its official scorer")
        agent = config.agent_config
        if agent.get("system_prompt") != SYSTEM_PROMPT:
            errors.append(
                "FlashInfer requires the pinned system_prompt from its example config"
            )
        if agent.get("max_retries") != 0:
            errors.append("FlashInfer Direct baseline requires max_retries=0")
        if config.task_retries != 0:
            errors.append("FlashInfer Direct baseline requires task_retries=0")
        if (
            not agent.get("model")
            or not isinstance(agent.get("max_tokens"), int)
            or agent["max_tokens"] <= 0
        ):
            errors.append(
                "Pin FlashInfer model and positive max_tokens before generation"
            )
        if "temperature" not in agent:
            errors.append("Pin FlashInfer temperature before generation")
        return errors

    def default_scorer(self) -> str:
        return self.name

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        allowed = {"dataset_root", "manifest_path", "stage", "language"}
        if set(config) - allowed:
            raise ValueError(
                f"Unknown FlashInfer data settings: {sorted(set(config) - allowed)}"
            )
        language = config.get("language", "triton")
        if language not in {"triton", "python"}:
            raise ValueError(
                "This adapter supports single-file triton/python; other languages are an integration gap"
            )
        root = Path(config["dataset_root"]).expanduser().resolve()
        manifest = read_manifest(Path(config["manifest_path"]), root)
        stage = config.get("stage", "smoke10")
        names = select_definitions(manifest, stage)
        verify_selected_blobs(root, manifest, names)
        inventory = {
            k: v for k, v in manifest.items() if k not in {"definitions", "workloads"}
        }
        inventory["definition_inventory"] = {
            name: {
                "op_type": definition["op_type"],
                "workload_count": len(manifest["workloads"][name]),
            }
            for name, definition in manifest["definitions"].items()
        }
        tasks = []
        for name in names:
            definition = manifest["definitions"][name]
            problem = (
                f"Implement this FlashInfer-Bench definition using {language}.\n"
                "Return a single main.py source file, optionally in one fenced code block. "
                "Export run with inputs in the definition's input order; return outputs in "
                "the definition's output order (return-style, not destination-passing). "
                "Handle all valid workload shapes. Do not import flashinfer_bench or read "
                "benchmark files. No tools, tests, repair turns or existing optimized solutions are provided.\n"
                "The reference below specifies semantics, not a pre-optimized solution.\n"
                + json.dumps(definition, ensure_ascii=False, indent=2)
            )
            tasks.append(
                BenchmarkTask(
                    task_id=name,
                    problem=problem,
                    ground_truth=None,
                    metadata={
                        "flashinfer": {
                            "inventory": inventory,
                            "definition": definition,
                            "workloads": manifest["workloads"][name],
                            "dataset_root": str(root),
                            "stage": stage,
                            "selected_definitions": names,
                            "language": language,
                            "prompt_version": PROMPT_VERSION,
                            "prompt_sha256": digest(problem),
                        }
                    },
                )
            )
        return tasks
