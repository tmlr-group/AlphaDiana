"""Opt-in audit budgets, validated before any agent is started."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AuditConfig:
    enabled: bool = False
    agent_name: str = "pi"
    agent_config: dict = field(default_factory=dict)
    max_model_calls: int = 48
    calls_per_session: int = 8
    probe_timeout_sec: int = 30
    total_time_sec: int = 1800
    max_repair_rounds: int = 1
    max_probe_repairs: int = 2
    max_compile_fixes: int = 2
    probe_sessions: int = 3
    reaudit_reserve_calls: int = 0

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("audit.enabled must be boolean")
        for name in (
            "max_model_calls",
            "calls_per_session",
            "probe_timeout_sec",
            "total_time_sec",
            "probe_sessions",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"audit.{name} must be a positive integer")
        for name in (
            "max_repair_rounds",
            "max_probe_repairs",
            "max_compile_fixes",
            "reaudit_reserve_calls",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"audit.{name} must be a nonnegative integer")
        if self.calls_per_session > self.max_model_calls:
            raise ValueError("audit.calls_per_session cannot exceed max_model_calls")
        if self.reaudit_reserve_calls + self.calls_per_session > self.max_model_calls:
            raise ValueError(
                "audit.reaudit_reserve_calls must leave one full probe session"
            )
        if self.agent_name != "pi":
            raise ValueError(
                "audit currently requires the Pi runtime request-budget contract"
            )
        if not isinstance(self.agent_config, dict):
            raise TypeError("audit.agent_config must be a mapping")
        if self.enabled:
            if "runtime_settings" in self.agent_config:
                raise ValueError("audit request budgets cannot use runtime_settings")
            from alphadiana.harness._native.configuration import validate_config

            if self.agent_config.get("runtime", "podman") != "podman":
                raise ValueError("audit requires isolated Podman model sessions")
            if set(self.agent_config) & {
                "candidate_root",
                "candidate_entry",
                "training",
                "output_files",
                "max_turns",
                "final_response_retries",
                "max_model_calls",
                "_execution_id",
            }:
                raise ValueError(
                    "audit owns output files, model budgets and session identity"
                )
            validate_config(self.agent_config, harness=self.agent_name)

    @classmethod
    def parse(cls, value: Any) -> AuditConfig:
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            raise TypeError("audit must be a mapping")
        unknown = set(value) - cls.__dataclass_fields__.keys()
        if unknown:
            raise ValueError(f"Unknown audit fields: {sorted(unknown)}")
        return cls(**value)


def validate_audit_run(config) -> list[str]:
    """Refuse unsupported combinations instead of silently skipping audit."""
    if not config.audit.enabled:
        return []
    errors = []
    if config.ale_feedback is not None:
        errors.append("audit cannot be combined with ale_feedback")
    if "runtime_settings" in config.agent_config:
        errors.append("audit repair request budgets cannot use solver runtime_settings")
    if (
        config.scorer_name != "skysynth_kvstore"
        or config.benchmark_name != "skysynth_kvstore"
    ):
        errors.append(
            "audit requires SkySynth-format KV tasks and their original-test scorer"
        )
    if (
        config.agent_name != "pi"
        or config.agent_config.get("runtime", "podman") != "podman"
    ):
        errors.append("audit repair currently requires the existing Pi Podman solver")
    if set(config.agent_config) & {"candidate_root", "candidate_entry", "training"}:
        errors.append(
            "audit cannot carry solver extensions or training into independent repairs"
        )
    if config.task_retries != 0:
        errors.append(
            "audit requires task_retries=0; budgets apply to one task/sample attempt"
        )
    return errors
