"""One FlashInfer definition per task; workloads remain verifier-private."""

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
AGENT_PROMPT_VERSION = "flashinfer-agent-file-v1"
SYSTEM_PROMPT = (
    "Implement the requested GPU kernel. Return only one complete Python source file."
)
PROMPT_PROFILES = {"direct": PROMPT_VERSION, "agent_file": AGENT_PROMPT_VERSION}


def _apollo_recipe_errors(agent_config: dict) -> list[str]:
    """Admit only a solver that cannot read the dataset snapshot or score itself.

    Direct has no tools. A tool-using Apollo subject must run Pi with only
    AlphaApollo's workspace tools inside rootless Podman, where the task
    directory is the only host path (no dataset root, network or GPU).
    """
    from alphadiana.results.apollo_boundary import describe, workspace_only_errors

    if agent_config.get("tool_session") is not None:
        # Diana's task-owned MCP session runs its tools on the host.
        return ["FlashInfer Apollo boundary: tool_session is not allowed"]

    try:
        from alphaapollo.execution import load_run_config

        recipe = load_run_config(Path(agent_config["config_path"]))
    except (ImportError, KeyError, OSError, TypeError, ValueError) as exc:
        return [f"FlashInfer could not load the Apollo solver recipe: {exc}"]
    return [
        f"FlashInfer Apollo boundary: {error}"
        for error in workspace_only_errors(describe(recipe), candidate_file="main.py")
    ]


@register_benchmark("flashinfer_bench")
class FlashInferBenchmark(Benchmark):
    name = "flashinfer_bench"
    # Direct requests may overlap; the scorer serializes official GPU evaluation.
    requires_serial_execution = False

    @classmethod
    def validate_experiment_config(cls, config) -> list[str]:
        errors = super().validate_experiment_config(config)
        profile = config.benchmark_config.get("prompt_profile", "direct")
        if config.agent_name == "apollo":
            # Apollo is an evaluated subject: one sample, no retries, public
            # problem only, and the scorer/evaluator contract is unchanged.
            if config.num_samples != 1:
                errors.append("FlashInfer Apollo evaluation requires num_samples=1")
            if config.task_retries != 0:
                errors.append("FlashInfer Apollo evaluation requires task_retries=0")
            if profile != "agent_file":
                errors.append(
                    "FlashInfer Apollo evaluation requires data prompt_profile: agent_file"
                )
            if config.scorer_name != "flashinfer_bench":
                errors.append("FlashInfer requires its official scorer")
            return errors + _apollo_recipe_errors(config.agent_config)
        if config.agent_name != "direct_llm" or config.num_samples != 1:
            errors.append(
                "FlashInfer requires direct_llm (or the apollo subject) and num_samples=1"
            )
        if profile != "direct":
            errors.append("FlashInfer Direct baseline requires prompt_profile: direct")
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
        allowed = {
            "dataset_root",
            "manifest_path",
            "stage",
            "language",
            "definitions",
            "prompt_profile",
        }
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
        names = select_definitions(manifest, stage, config.get("definitions"))
        profile = config.get("prompt_profile", "direct")
        if profile not in PROMPT_PROFILES:
            raise ValueError(f"prompt_profile must be one of {sorted(PROMPT_PROFILES)}")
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
            interface = (
                "Export run with inputs in the definition's input order; return outputs in "
                "the definition's output order (return-style, not destination-passing). "
                "Handle all valid workload shapes. Do not import flashinfer_bench or read "
                "benchmark files. "
            )
            if profile == "direct":
                submission = (
                    "Return a single main.py source file, optionally in one fenced code block. "
                    + interface
                    + "No tools, tests, repair turns or existing optimized solutions are provided.\n"
                )
            else:
                submission = (
                    "Write one complete single-file implementation to main.py in your "
                    "working directory; the frozen main.py is the submitted candidate. "
                    + interface
                    + "No official evaluation feedback, workloads or existing optimized "
                    "solutions are provided.\n"
                )
            problem = (
                f"Implement this FlashInfer-Bench definition using {language}.\n"
                + submission
                + "The reference below specifies semantics, not a pre-optimized solution.\n"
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
                            "prompt_version": PROMPT_PROFILES[profile],
                            "prompt_sha256": digest(problem),
                        }
                    },
                )
            )
        return tasks
