"""Run the FlashInfer Direct recipe through Diana's public API.

Requires explicit execution opt-in in the YAML, an approved Core installation,
the pinned FlashInfer extra and a separately approved GPU environment.
"""

import argparse
from copy import deepcopy
from pathlib import Path

import alphadiana as diana
from alphadiana.workflows.config.experiment_config import ExperimentConfig


def recipe(config: ExperimentConfig, model_revision: str):
    """Freeze resolved non-secret generation settings in the standard manifest."""
    if not model_revision.strip():
        raise ValueError(
            "Record an immutable model revision or provider deployment identifier"
        )
    if config.benchmark_name != "flashinfer_bench" or config.sandbox_name is not None:
        raise ValueError(
            "Use the FlashInfer recipe inside an already isolated GPU environment"
        )
    metadata = deepcopy(config.metadata)
    generation = {
        key: value
        for key, value in config.agent_config.items()
        if key not in {"api_key", "api_base"}
    }
    metadata["flashinfer_protocol"] = {
        "model_revision": model_revision,
        "generation": generation,
        "generation_policy": "one candidate per definition; no retries",
    }
    execution = diana.runner(
        run_id=config.run_id,
        output_dir=config.output_dir,
        max_concurrent=config.max_concurrent,
        redo_all=config.redo_all,
        sandbox_retries=config.sandbox_retries,
        num_samples=config.num_samples,
        task_retries=config.task_retries,
        task_retry_on_recoverable_only=config.task_retry_on_recoverable_only,
        strict_report=config.strict_report,
        strict_isolation=config.strict_isolation,
        metrics=config.metrics,
        metadata=metadata,
    )
    components = {
        "agent": diana.agent(
            config.agent_name, version=config.agent_version, **config.agent_config
        ),
        "data": diana.dataset(config.benchmark_name, **config.benchmark_config),
        "scorer": diana.scorer.create(config.scorer_name, **config.scorer_config),
    }
    return execution, components


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument(
        "--reuse-smoke", type=Path, help="Original smoke10 result JSONL for a full run"
    )
    args = parser.parse_args()
    execution, components = recipe(
        ExperimentConfig.from_yaml(str(args.config)), args.model_revision
    )
    if args.reuse_smoke is not None:
        from alphadiana.workflows.flashinfer import prepare_full_run

        prepare_full_run(execution.configuration(**components), args.reuse_smoke)
    artifacts = execution.compute(**components)
    print(artifacts.path)


if __name__ == "__main__":
    main()
