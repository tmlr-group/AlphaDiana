"""Versioned campaign plans over existing configurations, runners and artifacts.

Planning reads configuration only. Execution binds the actual task population
and runtime under each Runner's existing lease before any attempt is admitted.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from alphadiana.workflows.campaign_assets import SNAPSHOT_KEY
from alphadiana.workflows.config.experiment_config import ExperimentConfig, deep_merge

CAMPAIGN_PLAN_VERSION = 1
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_ENV_REF = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")


def _environment_field(key: str) -> bool:
    return key.lower() in {"env", "environment", "extra_env", "env_vars"}


def _secret(key: str, *, environment: bool = False) -> bool:
    from alphadiana.results.store import _looks_sensitive_key

    return key.lower() == "token" or _looks_sensitive_key(
        key, environment=environment or key.isupper()
    )


def _name(value: object, label: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError(f"{label} must be a safe name of at most 64 characters")
    return value


def _canonical(value):
    if isinstance(value, bytes):
        return {"bytes_sha256": hashlib.sha256(value).hexdigest(), "length": len(value)}
    if isinstance(value, Mapping):
        return {key: _canonical(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    return value


def _digest(value) -> str:
    try:
        encoded = json.dumps(
            _canonical(value), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Campaign inputs require finite JSON values or bytes"
        ) from error
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _without_credentials(value, *, environment=False):
    if isinstance(value, dict):
        return {
            key: item
            if key == SNAPSHOT_KEY
            else _without_credentials(item, environment=_environment_field(key))
            for key, item in value.items()
            if not _secret(key, environment=environment)
        }
    if isinstance(value, list):
        return [_without_credentials(item, environment=environment) for item in value]
    return value


def _campaign_value(config: ExperimentConfig) -> dict:
    # Frozen campaigns predate the Auditor; keep their digests unchanged and
    # never snapshot the audit model's resolved credentials.
    if config.audit.enabled:
        raise ValueError("Auditor runs are not supported by frozen campaigns")
    value = asdict(config)
    value.pop("audit")
    return value


def configuration_digest(config: ExperimentConfig) -> str:
    value = _campaign_value(config)
    if SNAPSHOT_KEY in value["agent_config"]:
        value["agent_config"]["skill_folder"] = (
            "frozen:" + value["agent_config"][SNAPSHOT_KEY]["sha256"]
        )
    for key in ("run_id", "output_dir", "redo_all"):
        value.pop(key)
    value["metadata"].pop("campaign_plan", None)
    for field in ("agent_config", "scorer_config", "sandbox_config"):
        value[field] = _without_credentials(value[field])
    prepared = value["agent_config"].get("prepared_runtime")
    if isinstance(prepared, dict):
        for field in (
            "reused",
            "installed",
            "preparation_seconds",
            "preparation_steps",
        ):
            prepared.pop(field, None)
    return _digest(value)


def _credential_references(value, *, resolve=False, environment=False):
    """Keep credentials as references on disk and out of semantic hashes."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == SNAPSHOT_KEY:
                result[key] = item
                continue
            if _secret(key, environment=environment):
                if item is None:
                    result[key] = None
                    continue
                if not isinstance(item, str):
                    raise ValueError(
                        f"Campaign {key} must use a string environment reference"
                    )
                if item not in {"", "EMPTY"} and not _ENV_REF.fullmatch(item):
                    raise ValueError(
                        f"Campaign {key} must use an environment reference"
                    )
                result[key] = os.path.expandvars(item) if resolve else item
                if resolve and _ENV_REF.fullmatch(result[key]):
                    result[key] = ""
            else:
                result[key] = _credential_references(
                    item, resolve=resolve, environment=_environment_field(key)
                )
        return result
    if isinstance(value, list):
        return [
            _credential_references(item, resolve=resolve, environment=environment)
            for item in value
        ]
    return value


def _snapshot(config: ExperimentConfig, source: dict) -> str:
    """Freeze resolved public values, retaining only credential references."""
    value = _campaign_value(config)

    def credential_reference(key, resolved, raw):
        from alphadiana.workflows.config.experiment_config import _is_blank_config_value

        declared = raw.get(key)
        if isinstance(declared, str) and _ENV_REF.fullmatch(declared):
            return declared
        if isinstance(resolved, str) and _ENV_REF.fullmatch(resolved):
            return resolved
        if _is_blank_config_value(declared) and not _is_blank_config_value(resolved):
            if key in {"api_key", "OPENAI_API_KEY"}:
                return "${OPENAI_API_KEY}"
        return declared if key in raw else ""

    def restore(resolved, raw, *, environment=False):
        if isinstance(resolved, dict):
            raw = raw if isinstance(raw, dict) else {}
            return {
                key: item
                if key == SNAPSHOT_KEY
                else (
                    credential_reference(key, item, raw)
                    if _secret(key, environment=environment)
                    else restore(
                        item, raw.get(key), environment=_environment_field(key)
                    )
                )
                for key, item in resolved.items()
            }
        if isinstance(resolved, list):
            return [
                restore(
                    item,
                    raw[index] if isinstance(raw, list) and index < len(raw) else None,
                    environment=environment,
                )
                for index, item in enumerate(resolved)
            ]
        return resolved

    sources = {
        "agent_config": source.get("agent", {}).get("config", {}),
        "scorer_config": source.get("scorer", {}).get("config", {}),
        "sandbox_config": source.get("env", source.get("sandbox", {})) or {},
    }
    sources["sandbox_config"] = sources["sandbox_config"].get("config", {})
    for field, raw in sources.items():
        value[field] = restore(value[field], raw)
        _credential_references(value[field])
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _task_ids(config: ExperimentConfig) -> tuple[str, ...] | None:
    if config.benchmark_name == "custom":
        selected = [item["id"] for item in config.benchmark_config.get("problems", [])]
    else:
        # Benchmark selectors can differ from final IDs and loader ordering.
        # Their canonical population becomes available at Runner admission.
        return None
    if selected is None:
        return None
    if not isinstance(selected, (list, tuple)) or not selected:
        raise ValueError("A declared campaign task population must be non-empty")
    from alphadiana.results.paths import relative_result_path

    result = tuple(str(item) for item in selected)
    for item in result:
        relative_result_path(item, label="Campaign task ID")
    if len(set(result)) != len(result):
        raise ValueError("Duplicate campaign task IDs")
    return result


@dataclass(frozen=True)
class PlannedRun:
    variant_id: str
    run_id: str
    configuration_digest: str
    expected_task_ids: tuple[str, ...] | None
    configuration_json: str

    def configuration(self) -> ExperimentConfig:
        value = json.loads(self.configuration_json)
        for field in ("agent_config", "scorer_config", "sandbox_config"):
            value[field] = _credential_references(value[field], resolve=True)
        config = ExperimentConfig(**value)
        if configuration_digest(config) != self.configuration_digest:
            raise ValueError("Frozen campaign configuration identity differs")
        return config

    def summary(self) -> dict:
        config = json.loads(self.configuration_json)
        return {
            "variant_id": self.variant_id,
            "run_id": self.run_id,
            "configuration_digest": self.configuration_digest,
            "agent": config["agent_name"],
            "declared_version": config["agent_version"],
            "opencode_version": config["agent_config"].get("opencode_version"),
            "expected_tasks": len(self.expected_task_ids)
            if self.expected_task_ids is not None
            else None,
            "num_samples": config["num_samples"],
        }


@dataclass(frozen=True)
class CampaignPlan:
    campaign_id: str
    max_concurrent_attempts: int
    runs: tuple[PlannedRun, ...]

    def summary(self) -> dict:
        variants = [run.summary() for run in self.runs]
        unresolved = [
            item["variant_id"] for item in variants if item["expected_tasks"] is None
        ]
        return {
            "schema_version": CAMPAIGN_PLAN_VERSION,
            "campaign_id": self.campaign_id,
            "max_concurrent_attempts": self.max_concurrent_attempts,
            "variants": variants,
            "expected_samples": None
            if unresolved
            else sum(item["expected_tasks"] * item["num_samples"] for item in variants),
            "unresolved_task_sets": unresolved,
        }

    def save(self, path: str | Path) -> None:
        """Save private execution inputs; summary() is the public projection."""
        from alphacore.storage import atomic_json

        path = Path(path).expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(
            path,
            {
                "schema_version": CAMPAIGN_PLAN_VERSION,
                "campaign_id": self.campaign_id,
                "max_concurrent_attempts": self.max_concurrent_attempts,
                "runs": [asdict(run) for run in self.runs],
            },
        )

    @classmethod
    def load(cls, path: str | Path) -> CampaignPlan:
        value = json.loads(Path(path).read_text())
        if value.get("schema_version") != CAMPAIGN_PLAN_VERSION:
            raise ValueError("Unsupported frozen campaign schema_version")
        runs = tuple(
            PlannedRun(
                **{
                    **run,
                    "expected_task_ids": tuple(run["expected_task_ids"])
                    if run["expected_task_ids"] is not None
                    else None,
                }
            )
            for run in value["runs"]
        )
        plan = cls(value["campaign_id"], value["max_concurrent_attempts"], runs)
        _validate_plan(plan)
        return plan

    def run(self, *, cancel_event: threading.Event | None = None):
        from alphadiana.workflows.batch_runner import BatchRunner
        from alphadiana.workflows.config.validator import ConfigValidator

        from alphadiana.workflows.setup.components import register_builtin_components
        from alphadiana.harness.registry import AgentRegistry
        from alphadiana.benchmarks.registry import BenchmarkRegistry
        from alphadiana.scorer.registry import ScorerRegistry
        from alphadiana.harness.environments.registry import SandboxRegistry

        _validate_plan(self)
        if cancel_event is not None and cancel_event.is_set():
            return [None] * len(self.runs)
        configs = [run.configuration() for run in self.runs]
        register_builtin_components()
        for config in configs:
            for registry, name in (
                (AgentRegistry, config.agent_name),
                (BenchmarkRegistry, config.benchmark_name),
                (ScorerRegistry, config.scorer_name),
            ):
                registry.get(name)
            if config.sandbox_name:
                SandboxRegistry.get(config.sandbox_name)
        errors = [
            f"{config.run_id}: {error}"
            for config in configs
            for error in ConfigValidator().validate(config)
        ]
        if errors:
            raise ValueError("Invalid campaign: " + "; ".join(errors))
        from alphadiana.command_api import check_runtime, RuntimePreflightError

        for config in configs:
            runtime = check_runtime(config)
            if runtime is not None and (
                runtime.service_failures or runtime.ownership_failures
            ):
                raise RuntimePreflightError(runtime)
        return BatchRunner(
            configs,
            parallel=True,
            max_workers=min(len(configs), self.max_concurrent_attempts),
            max_concurrent_attempts=self.max_concurrent_attempts,
            cancel_event=cancel_event,
        ).run()

    def artifacts(self):
        from alphadiana.results.artifacts import Artifacts

        return [
            Artifacts(Path(run.configuration().output_dir) / f"{run.run_id}.jsonl")
            for run in self.runs
        ]


def _validate_plan(plan):
    _name(plan.campaign_id, "campaign_id")
    if (
        type(plan.max_concurrent_attempts) is not int
        or plan.max_concurrent_attempts < 1
    ):
        raise ValueError("max_concurrent_attempts must be a positive integer")
    if not plan.runs:
        raise ValueError("A campaign must contain at least one variant")
    ids, digests, destinations = set(), set(), set()
    for run in plan.runs:
        config = run.configuration()
        expected = _task_ids(config)
        declared = {
            "schema_version": CAMPAIGN_PLAN_VERSION,
            "campaign_id": plan.campaign_id,
            "variant_id": run.variant_id,
            "configuration_digest": run.configuration_digest,
            "expected_task_ids": list(expected) if expected is not None else None,
        }
        if (
            expected != run.expected_task_ids
            or config.metadata.get("campaign_plan") != declared
        ):
            raise ValueError("Frozen campaign population or admission metadata differs")
        destination = (
            str(Path(config.output_dir).expanduser().resolve()),
            config.run_id,
        )
        for field in ("num_samples", "max_concurrent"):
            if type(getattr(config, field)) is not int or getattr(config, field) < 1:
                raise ValueError(f"{field} must be a positive integer")
        if run.run_id != config.run_id or not _NAME.fullmatch(run.variant_id):
            raise ValueError("Frozen campaign run/variant identity is invalid")
        if (
            run.run_id in ids
            or run.configuration_digest in digests
            or destination in destinations
        ):
            raise ValueError("Duplicate campaign variant or output destination")
        ids.add(run.run_id)
        digests.add(run.configuration_digest)
        destinations.add(destination)


def plan_campaign(source: Mapping | str | Path) -> CampaignPlan:
    """Expand complete declarative variants without creating runtimes or outputs."""
    raw = (
        yaml.safe_load(Path(source).read_text())
        if isinstance(source, (str, Path))
        else dict(source)
    )
    if (
        not isinstance(raw, dict)
        or type(raw.get("schema_version")) is not int
        or raw["schema_version"] != CAMPAIGN_PLAN_VERSION
    ):
        raise ValueError("Versioned campaigns require schema_version: 1")
    allowed = {
        "schema_version",
        "campaign_id",
        "max_concurrent_attempts",
        "defaults",
        "variants",
    }
    if set(raw) - allowed:
        raise ValueError(
            "Unknown campaign fields: " + ", ".join(sorted(set(raw) - allowed))
        )
    campaign_id = _name(raw.get("campaign_id"), "campaign_id")
    defaults = raw.get("defaults", {})
    variants = raw.get("variants")
    if not isinstance(defaults, dict) or not isinstance(variants, list) or not variants:
        raise ValueError(
            "Campaign defaults must be a mapping and variants a non-empty list"
        )
    runs = []
    explicit_labels = set()
    for variant in variants:
        if not isinstance(variant, dict):
            raise ValueError("Each campaign variant must be a configuration mapping")
        values = {key: item for key, item in variant.items() if key != "id"}
        merged = deep_merge(defaults, values)
        config_fields = {
            "agent",
            "benchmark",
            "data",
            "scorer",
            "env",
            "sandbox",
            "max_concurrent",
            "output_dir",
            "num_samples",
            "sandbox_retries",
            "task_retries",
            "task_retry_on_recoverable_only",
            "strict_report",
            "strict_isolation",
            "metadata",
            "metrics",
            "run_id",
            "redo_all",
            "audit",
        }
        if set(merged) - config_fields:
            raise ValueError(
                "Unknown campaign configuration fields: "
                + ", ".join(sorted(set(merged) - config_fields))
            )
        if "run_id" in merged or merged.get("redo_all"):
            raise ValueError(
                "Campaigns derive run_id; select a new campaign_id instead of redo_all"
            )
        if "campaign_plan" in merged.get("metadata", {}):
            raise ValueError("metadata.campaign_plan is owned by campaign planning")
        for section in ("agent", "scorer", "env", "sandbox"):
            component = merged.get(section)
            if isinstance(component, dict):
                _credential_references(component.get("config", {}))
        config = ExperimentConfig.from_mapping(merged)
        if config.audit.enabled:
            raise ValueError("Auditor runs are not supported by frozen campaigns")
        from alphadiana.workflows.campaign_assets import freeze_agent_assets

        freeze_agent_assets(config.agent_config)
        from alphadiana.scorer.registry import ScorerRegistry, load_builtin_scorers

        load_builtin_scorers()
        config.scorer_config = ScorerRegistry.get(config.scorer_name).resolve_config(
            config.scorer_config
        )
        label = _name(variant.get("id", config.agent_name), "variant id")
        if "id" in variant:
            if label in explicit_labels:
                raise ValueError("Duplicate explicit campaign variant id")
            explicit_labels.add(label)
        digest = configuration_digest(config)
        variant_id = label[:40] + "-" + digest.removeprefix("sha256:")[:20]
        run_id = campaign_id + "__" + variant_id
        config.run_id = run_id
        expected = _task_ids(config)
        config.metadata["campaign_plan"] = {
            "schema_version": CAMPAIGN_PLAN_VERSION,
            "campaign_id": campaign_id,
            "variant_id": variant_id,
            "configuration_digest": digest,
            "expected_task_ids": list(expected) if expected is not None else None,
        }
        runs.append(
            PlannedRun(variant_id, run_id, digest, expected, _snapshot(config, merged))
        )
    plan = CampaignPlan(campaign_id, raw.get("max_concurrent_attempts", 4), tuple(runs))
    _validate_plan(plan)
    return plan


def bind_campaign_run(config, tasks, agent_identity, *, task_inputs=None):
    """Freeze actual inputs under the Runner's existing run lease, before dispatch."""
    from alphacore.storage import atomic_json, read_bytes

    declared = config.metadata.get("campaign_plan")
    if declared is None:
        return
    if (
        not isinstance(declared, dict)
        or declared.get("schema_version") != CAMPAIGN_PLAN_VERSION
    ):
        raise ValueError("Invalid campaign_plan admission metadata")
    if configuration_digest(config) != declared.get("configuration_digest"):
        raise ValueError("Campaign configuration changed after planning")
    actual_ids = [task.task_id for task in tasks]
    if (
        declared.get("expected_task_ids") is not None
        and declared["expected_task_ids"] != actual_ids
    ):
        raise ValueError("Campaign task population differs from its plan")
    binding = {
        "schema_version": CAMPAIGN_PLAN_VERSION,
        **declared,
        "task_ids": actual_ids,
        "task_content_digest": _digest([asdict(task) for task in tasks]),
        "task_inputs_identity": task_inputs,
        "runtime_identity": agent_identity,
        "runtime_identity_status": "available"
        if agent_identity is not None
        else "unavailable",
    }
    # This is a provider-owned private file; public results retain IDs/digests.
    directory = Path(config.output_dir) / config.run_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "campaign_binding.json"
    if path.exists():
        previous = json.loads(read_bytes(directory, path.name, limit=1024 * 1024))
        if previous != binding:
            raise ValueError("Campaign task/runtime identity changed; use a new run_id")
    else:
        results = Path(config.output_dir) / f"{config.run_id}.jsonl"
        if results.exists() and results.stat().st_size:
            raise ValueError("Saved results lack campaign identity; use a new run_id")
        atomic_json(path, binding)
