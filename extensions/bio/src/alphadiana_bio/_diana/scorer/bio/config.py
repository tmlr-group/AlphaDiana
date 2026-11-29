"""Validated configuration for protected Bio ranking grading."""

from __future__ import annotations

import hashlib
import importlib.resources
import json
import math
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

import yaml

from .ledger import ValidationBudget
from .sandbox import PodmanEvaluationSandbox


def _mapping(value: object, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping")
    return value


def _keys(value: Mapping[str, Any], expected: set[str], where: str) -> None:
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown:
        raise ValueError(f"{where} has unknown keys: {sorted(unknown)}")
    if missing:
        raise ValueError(f"{where} is missing keys: {sorted(missing)}")


def _fraction(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be a real number")
    parsed = float(value)
    if not math.isfinite(parsed) or not 0.0 <= parsed <= 1.0:
        raise ValueError(f"{where} must be in [0, 1]")
    return parsed


def _positive_int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{where} must be a positive integer")
    return value


def _positive_float(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be a real number")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise ValueError(f"{where} must be positive")
    return parsed


@dataclass(frozen=True, slots=True)
class PerturbHDMetricConfig:
    """Metric settings sealed into the protected evaluator image."""

    budget_fraction: float
    fdr_target: float

    @classmethod
    def from_mapping(cls, value: object) -> PerturbHDMetricConfig:
        raw = _mapping(value, "grading.options.metrics")
        _keys(raw, {"budget_fraction", "fdr_target"}, "grading.options.metrics")
        return cls(
            budget_fraction=_fraction(
                raw["budget_fraction"], "grading.options.metrics.budget_fraction"
            ),
            fdr_target=_fraction(raw["fdr_target"], "grading.options.metrics.fdr_target"),
        )


@dataclass(frozen=True, slots=True)
class BioSandboxConfig:
    """Resource limits for one digest-pinned protected evaluator invocation."""

    entrypoint: str
    timeout_seconds: float
    max_input_bytes: int
    max_output_bytes: int
    memory: str
    pids_limit: int

    @classmethod
    def from_mapping(cls, value: object) -> BioSandboxConfig:
        raw = _mapping(value, "grading.options.sandbox")
        expected = {
            "entrypoint",
            "timeout_seconds",
            "max_input_bytes",
            "max_output_bytes",
            "memory",
            "pids_limit",
        }
        _keys(raw, expected, "grading.options.sandbox")
        entrypoint = raw["entrypoint"]
        memory = raw["memory"]
        if not isinstance(entrypoint, str) or not entrypoint.startswith("/"):
            raise ValueError("grading.options.sandbox.entrypoint must be an absolute path")
        if not isinstance(memory, str) or not memory:
            raise ValueError("grading.options.sandbox.memory must be non-empty")
        return cls(
            entrypoint=entrypoint,
            timeout_seconds=_positive_float(
                raw["timeout_seconds"], "grading.options.sandbox.timeout_seconds"
            ),
            max_input_bytes=_positive_int(
                raw["max_input_bytes"], "grading.options.sandbox.max_input_bytes"
            ),
            max_output_bytes=_positive_int(
                raw["max_output_bytes"], "grading.options.sandbox.max_output_bytes"
            ),
            memory=memory,
            pids_limit=_positive_int(raw["pids_limit"], "grading.options.sandbox.pids_limit"),
        )

    def build(self, *, image: str) -> PodmanEvaluationSandbox:
        """Bind runtime-built protected contents to the declared limits."""

        affinity = getattr(os, "sched_getaffinity", None)
        if affinity is None:
            cpus = 1.0
            cpu_affinity = None
        else:
            available = affinity(0)
            if not available:
                raise RuntimeError("no CPU is available for protected Bio grading")
            cpus = None
            cpu_affinity = str(min(available))
        return PodmanEvaluationSandbox(
            image=image,
            entrypoint=self.entrypoint,
            timeout_seconds=self.timeout_seconds,
            max_input_bytes=self.max_input_bytes,
            max_output_bytes=self.max_output_bytes,
            memory=self.memory,
            cpus=cpus,
            cpu_affinity=cpu_affinity,
            pids_limit=self.pids_limit,
        )


@dataclass(frozen=True, slots=True)
class BioGradingConfig:
    """Complete application-side contract for PerturbHD ranking grading."""

    metrics: PerturbHDMetricConfig
    validation_max_calls: int
    sandbox: BioSandboxConfig
    type: str = "bio_perturb_hd"

    @classmethod
    def from_mapping(cls, value: object) -> BioGradingConfig:
        raw = _mapping(value, "grading")
        _keys(raw, {"type", "options"}, "grading")
        if raw["type"] != "bio_perturb_hd":
            raise ValueError("grading.type must be 'bio_perturb_hd'")
        options = _mapping(raw["options"], "grading.options")
        _keys(options, {"metrics", "validation", "sandbox"}, "grading.options")
        validation = _mapping(options["validation"], "grading.options.validation")
        _keys(validation, {"max_calls"}, "grading.options.validation")
        return cls(
            metrics=PerturbHDMetricConfig.from_mapping(options["metrics"]),
            validation_max_calls=_positive_int(
                validation["max_calls"], "grading.options.validation.max_calls"
            ),
            sandbox=BioSandboxConfig.from_mapping(options["sandbox"]),
        )

    def validation_budget(self) -> ValidationBudget:
        return ValidationBudget(self.validation_max_calls)

    @property
    def digest(self) -> str:
        """Identify every result-affecting value in the packaged grading recipe."""

        payload = json.dumps(
            asdict(self),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
        return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def load_packaged_bio_grading_config() -> BioGradingConfig:
    """Load the single packaged Bio grading recipe."""

    resource = importlib.resources.files("alphadiana.scorer.bio").joinpath("bio_perturb_hd.yaml")
    raw = yaml.safe_load(resource.read_text(encoding="utf-8"))
    return BioGradingConfig.from_mapping(raw)


__all__ = [
    "BioGradingConfig",
    "BioSandboxConfig",
    "PerturbHDMetricConfig",
    "load_packaged_bio_grading_config",
]
