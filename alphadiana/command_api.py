"""Public evaluation command operations, independent of presentation frameworks.

Importing this module starts no runner, creates no directories, and checks no
services. Callers retain formatting and exit-code policy; Diana retains config
validation, runtime ownership checks, execution, and report semantics.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

COMMAND_API_VERSION = 1
_PROXY_VARS = (
    "ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY",
    "all_proxy", "http_proxy", "https_proxy",
)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConfigValidation:
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


class ConfigValidationError(ValueError):
    def __init__(self, validation: ConfigValidation):
        self.validation = validation
        super().__init__("Config validation failed: " + "; ".join(validation.errors))


class BenchmarkPreflightError(RuntimeError):
    """A selected benchmark could not load its preflight task set."""


@dataclass(frozen=True)
class RuntimeStatus:
    ports: Any
    services: dict[str, bool | str]
    ownership: dict[str, bool | str]

    @property
    def service_failures(self) -> dict[str, bool | str]:
        # The compute command historically treats Docker as diagnostic only.
        return {k: v for k, v in self.services.items() if v is not True and k != "docker"}

    @property
    def ownership_failures(self) -> dict[str, str]:
        return ownership_failures(self.ownership)


class RuntimePreflightError(RuntimeError):
    def __init__(self, status: RuntimeStatus):
        self.status = status
        super().__init__("ROCK runtime preflight failed")


@dataclass(frozen=True)
class EnvironmentStatus:
    runtime: RuntimeStatus
    ports_file: Path | None
    rock_root: str
    redis_container: str

    @property
    def healthy(self) -> bool:
        return all(value is True for value in (
            *self.runtime.services.values(), *self.runtime.ownership.values(),
        ))


@dataclass(frozen=True)
class SavedReport:
    filename: str
    summary: Any | None
    markdown: str | None


def load_config(config_yaml: str | Path, *, overrides: Sequence[str] = (), redo_all: bool = False):
    from alphadiana.workflows.config.experiment_config import ExperimentConfig, deep_merge, parse_override

    merged: dict = {}
    for override in overrides:
        merged = deep_merge(merged, parse_override(override))
    if redo_all:
        merged = deep_merge(merged, {"redo_all": True})
    return ExperimentConfig.from_yaml(str(config_yaml), overrides=merged or None)


def validate_config(config) -> ConfigValidation:
    from alphadiana.workflows.config.validator import ConfigValidator

    validator = ConfigValidator()
    errors = tuple(validator.validate(config))
    # Keep the original single-command ordering: warnings follow valid config.
    return ConfigValidation(errors, tuple(validator.warnings(config)) if not errors else ())


def preflight_benchmark(config) -> int | None:
    """Return the Terminal-Bench task count, or None for other benchmarks."""
    if getattr(config, "benchmark_name", "") != "terminal_bench2":
        return None
    from alphadiana.benchmarks.terminal_bench2.benchmark import TerminalBench2Benchmark

    try:
        return len(TerminalBench2Benchmark().load_tasks(config.benchmark_config))
    except Exception as exc:
        raise BenchmarkPreflightError(str(exc)) from exc


def ownership_failures(results: dict[str, bool | str]) -> dict[str, str]:
    return {name: str(status) for name, status in results.items() if status is not True}


def warn_proxy() -> bool:
    """Log only variable names; never include proxy credentials or values."""
    names = sorted(name for name in _PROXY_VARS if name in os.environ)
    if names:
        logger.warning(
            "Proxy variables detected: %s. This may cause network issues "
            "inside ROCK sandboxes. Run 'source scripts/rock_env.sh' to unset them.",
            ", ".join(names),
        )
    return bool(names)


def check_runtime(config) -> RuntimeStatus | None:
    from alphadiana.harness.openclaw.gateway_pool import is_openclaw_autodeploy

    if config.sandbox_name != "rock" and not is_openclaw_autodeploy(config):
        return None
    from alphadiana.harness.environments.rock_ports import (
        check_rock_service_ownership, check_rock_services, resolve_rock_ports_from_env,
    )

    ports = resolve_rock_ports_from_env()
    return RuntimeStatus(ports, check_rock_services(ports, timeout=5.0),
        check_rock_service_ownership(ports))


def run_experiment(config, *, observer: Callable[[str, object], None] | None = None):
    """Validate, preflight, and execute with unconditional owned runner teardown.

    The optional observer receives ``validation``, ``benchmark`` (task count),
    and ``runtime`` records, in that order. It controls presentation only and
    cannot bypass the provider's validation or service ownership checks.
    Strict report failure remains in the returned summary for the caller to
    display before choosing an exit code.
    """
    from alphadiana.workflows.runner import Runner

    def emit(stage: str, value: object) -> None:
        if observer is not None:
            observer(stage, value)

    validation = validate_config(config)
    emit("validation", validation)
    if validation.errors:
        raise ConfigValidationError(validation)
    emit("benchmark", preflight_benchmark(config))
    warn_proxy()
    runtime = check_runtime(config)
    emit("runtime", runtime)
    if runtime is not None and (runtime.service_failures or runtime.ownership_failures):
        raise RuntimePreflightError(runtime)
    runner = Runner(config)
    try:
        runner.setup()
        return runner.run()
    finally:
        runner.teardown()


def run_batch(
    config_yamls: Sequence[str | Path], *, overrides: Sequence[str] = (),
    parallel: bool = False, observer: Callable[[ConfigValidation], None] | None = None,
):
    """Validate the entire batch before starting the existing BatchRunner."""
    from alphadiana.workflows.batch_runner import BatchRunner
    from alphadiana.workflows.config.validator import ConfigValidator

    configs = [load_config(path, overrides=overrides) for path in config_yamls]
    validator = ConfigValidator()
    errors, warnings = [], []
    for config in configs:
        errors.extend(f"{config.run_id}: {error}" for error in validator.validate(config))
        warnings.extend(f"{config.run_id}: {warning}" for warning in validator.warnings(config))
    validation = ConfigValidation(tuple(errors), tuple(warnings))
    if observer is not None:
        observer(validation)
    if errors:
        raise ConfigValidationError(validation)
    return BatchRunner(configs, parallel=parallel).run()


def saved_reports(results_dir: str | Path) -> list[SavedReport]:
    from alphadiana.analysis.export import ReportGenerator
    from alphadiana.results.store import ResultStore

    generator = ReportGenerator()
    reports = []
    for path in sorted(Path(results_dir).iterdir()):
        if path.suffix != ".jsonl" or not path.is_file():
            continue
        store = ResultStore(output_dir=str(results_dir), run_id=path.stem)
        if not store.load():
            reports.append(SavedReport(path.name, None, None))
            continue
        summary = generator.generate(store)
        reports.append(SavedReport(path.name, summary, generator.to_markdown(summary)))
    return reports


def environment_status() -> EnvironmentStatus:
    from alphadiana.harness.environments.rock_ports import (
        _find_rock_ports_env_file, check_rock_service_ownership,
        check_rock_services, default_rock_redis_container, resolve_rock_ports_from_env,
    )

    ports = resolve_rock_ports_from_env()
    ports_file = _find_rock_ports_env_file()
    rock_root = os.environ.get("ALPHADIANA_ROCK_ROOT", "ref/ROCK")
    redis_container = os.environ.get("ROCK_REDIS_CONTAINER", default_rock_redis_container())
    runtime = RuntimeStatus(ports, check_rock_services(ports), check_rock_service_ownership(ports))
    return EnvironmentStatus(runtime, ports_file, rock_root, redis_container)


def registered_benchmarks() -> list[str]:
    from alphadiana.benchmarks.registry import BenchmarkRegistry
    from alphadiana.workflows.setup.components import load_builtin_benchmarks

    load_builtin_benchmarks()
    return BenchmarkRegistry.list()


def analyzer(*args, **kwargs):
    """Return the existing public analyzer without loading it on command import."""
    from alphadiana import analyzer as create_analyzer

    return create_analyzer(*args, **kwargs)


def prepare_agent(config, *, cache_dir: str | Path, timeout: float = 600) -> dict:
    """Prepare only the selected agent software through the public API."""
    from alphadiana.api import agent, prepare_agent as prepare

    return prepare(
        agent(config.agent_name, version=config.agent_version, **config.agent_config),
        cache_dir=cache_dir, timeout=timeout,
    )


def plan_campaign(path: str | Path):
    """Read declarative campaign inputs without allocating execution resources."""
    from alphadiana.workflows.campaign import plan_campaign as plan

    return plan(path)


def run_campaign(path: str | Path, *, frozen: bool = False):
    from alphadiana.workflows.campaign import CampaignPlan

    plan = CampaignPlan.load(path) if frozen else plan_campaign(path)
    summaries = plan.run()
    if any(summary is None or summary.strict_report_failed for summary in summaries):
        raise RuntimeError("Campaign contains failed or incomplete runs; inspect saved evidence")
    if any(summary.valid_scored == 0 for summary in summaries):
        raise RuntimeError("Campaign contains a run with no valid scored results")
    return plan.summary()
