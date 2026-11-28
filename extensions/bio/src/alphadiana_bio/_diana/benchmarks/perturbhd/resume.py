"""Verify retained PerturbHD identities before accepting a resumed run."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alphadiana.workflows.config.experiment_config import ExperimentConfig


def validate_perturbhd_resume(config: ExperimentConfig) -> list[str]:
    """Check the benchmark and agent identities before reusing saved scores."""
    errors = []
    try:
        from alphadiana.results.store import ResultStore

        store = ResultStore(config.output_dir, config.run_id)
        completed = store.completed_task_ids(scorer_name=config.scorer_name)
        previous = store.manifest_path
        missing_identity = (
            "PerturbHD cached scores lack original task identity; "
            "restore the original run manifest or use a new run_id"
        )
        if not previous.is_file():
            return [missing_identity] if completed else []
        saved = json.loads(previous.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            return [missing_identity]
        current_sha = config.benchmark_config["manifest"]["sha256"]
        recorded = saved.get("task_metadata_by_id", {})
        if not isinstance(recorded, dict) or not completed <= recorded.keys():
            return [missing_identity]
        if saved.get("benchmark_name") != "perturbhd" or any(
            not isinstance(value, dict)
            or not isinstance(value.get("bio_manifest"), dict)
            or value["bio_manifest"].get("sha256") != current_sha
            for value in recorded.values()
        ):
            errors.append(
                "PerturbHD manifest changed; use a new run_id instead of reusing cached scores"
            )
        if (
            saved.get("agent_name") != config.agent_name
            or saved.get("agent_version") != config.agent_version
        ):
            errors.append("Bio agent name or version changed; use a new run_id")
        if config.agent_name == "pi":
            from alphadiana.harness.pi.agent import PiAgent

            if saved.get("agent_name") != "pi" or saved.get(
                "agent_identity"
            ) != PiAgent.configuration_identity(
                config.agent_config,
                environment_credentials="campaign_plan" in config.metadata,
            ):
                errors.append(
                    "Pi model or tool configuration changed; use a new run_id"
                )
        if config.agent_name == "apollo":
            from alphadiana.harness.apollo.agent import ApolloAgent

            try:
                current = ApolloAgent.configuration_identity(config.agent_config)
            except ImportError:
                return errors + [
                    "Apollo resume needs the installed alphaapollo package to compare "
                    "the recipe identity; install alphadiana[apollo] or use a new run_id"
                ]
            if saved.get("agent_name") != "apollo" or saved.get("agent_identity") != current:
                errors.append(
                    "Apollo recipe or tool configuration changed; use a new run_id"
                )
    except (ValueError, OSError, KeyError) as exc:
        errors.append(str(exc))
    return errors
