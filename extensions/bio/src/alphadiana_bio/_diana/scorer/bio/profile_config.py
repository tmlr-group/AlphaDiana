"""Validated configuration for protected Bio expression-profile prediction grading."""

from __future__ import annotations

import hashlib
import importlib.resources
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Literal

import yaml

from .config import BioSandboxConfig
from .ledger import ValidationBudget

DESStatus = Literal["enabled", "deferred"]
REQUIRED_PROFILE_BASELINES = ("cell_mean", "train_mean")
SUPPORTED_PROFILE_BASELINES = frozenset(REQUIRED_PROFILE_BASELINES)


def canonical_digest(value: object) -> str:
    """Compute a deterministic SHA-256 digest over canonical JSON."""
    payload = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _mapping(value: object, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{where} must be a mapping")
    return value


def _keys(
    value: Mapping[str, Any],
    required: set[str],
    where: str,
    *,
    optional: set[str] | None = None,
) -> None:
    allowed = required | (optional or set())
    unknown = set(value) - allowed
    missing = required - set(value)
    if unknown:
        raise ValueError(f"{where} has unknown keys: {sorted(unknown)}")
    if missing:
        raise ValueError(f"{where} is missing keys: {sorted(missing)}")


def _positive_int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{where} must be a positive integer")
    if value <= 0:
        raise ValueError(f"{where} must be a positive integer")
    return value


@dataclass(frozen=True, slots=True)
class ProfileMetricConfig:
    """Metric settings sealed into the protected profile evaluator image."""

    top_k_de: int
    baselines: tuple[str, ...] = REQUIRED_PROFILE_BASELINES
    des_status: DESStatus = "deferred"

    def __post_init__(self) -> None:
        if isinstance(self.top_k_de, bool) or not isinstance(self.top_k_de, int) or self.top_k_de < 2:
            raise ValueError("grading.options.metrics.top_k_de must be at least 2")
        normalized = _normalize_baselines(self.baselines)
        object.__setattr__(self, "baselines", normalized)
        if not isinstance(self.des_status, str) or self.des_status not in ("enabled", "deferred"):
            raise ValueError("grading.options.metrics.des_status must be 'enabled' or 'deferred'")

    @classmethod
    def from_mapping(cls, value: object) -> ProfileMetricConfig:
        raw = _mapping(value, "grading.options.metrics")
        _keys(
            raw,
            {"top_k_de", "baselines"},
            "grading.options.metrics",
            optional={"des_status"},
        )
        top_k_de = _positive_int(raw["top_k_de"], "grading.options.metrics.top_k_de")
        if top_k_de < 2:
            raise ValueError("grading.options.metrics.top_k_de must be at least 2")

        baselines = _normalize_baselines(raw["baselines"])

        des_status = raw.get("des_status", "deferred")
        if not isinstance(des_status, str) or des_status not in ("enabled", "deferred"):
            raise ValueError("grading.options.metrics.des_status must be 'enabled' or 'deferred'")

        return cls(
            top_k_de=top_k_de,
            baselines=baselines,
            des_status=des_status,  # type: ignore[arg-type]
        )


def _normalize_baselines(raw_baselines: object) -> tuple[str, ...]:
    if not isinstance(raw_baselines, (list, tuple)) or not raw_baselines:
        raise ValueError("grading.options.metrics.baselines must be a non-empty list")
    seen: list[str] = []
    for item in raw_baselines:
        if not isinstance(item, str) or item not in SUPPORTED_PROFILE_BASELINES:
            raise ValueError(
                "grading.options.metrics.baselines entries must be in "
                f"{sorted(SUPPORTED_PROFILE_BASELINES)}"
            )
        if item in seen:
            raise ValueError("grading.options.metrics.baselines must not contain duplicates")
        seen.append(item)
    if set(seen) != SUPPORTED_PROFILE_BASELINES:
        raise ValueError(
            "grading.options.metrics.baselines must include both 'cell_mean' and 'train_mean'"
        )
    return REQUIRED_PROFILE_BASELINES


@dataclass(frozen=True, slots=True)
class BioProfileGradingConfig:
    """Complete application-side contract for expression-profile prediction grading."""

    metrics: ProfileMetricConfig
    validation_max_calls: int
    sandbox: BioSandboxConfig
    type: str = "bio_profile_pred"

    @classmethod
    def from_mapping(cls, value: object) -> BioProfileGradingConfig:
        raw = _mapping(value, "grading")
        _keys(raw, {"type", "options"}, "grading")
        if raw["type"] != "bio_profile_pred":
            raise ValueError("grading.type must be 'bio_profile_pred'")
        options = _mapping(raw["options"], "grading.options")
        _keys(options, {"metrics", "validation", "sandbox"}, "grading.options")
        validation = _mapping(options["validation"], "grading.options.validation")
        _keys(validation, {"max_calls"}, "grading.options.validation")
        return cls(
            metrics=ProfileMetricConfig.from_mapping(options["metrics"]),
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
        return canonical_digest(asdict(self))


def load_packaged_profile_grading_config() -> BioProfileGradingConfig:
    """Load the packaged Bio expression-profile prediction grading recipe."""
    resource = importlib.resources.files("alphadiana.scorer.bio").joinpath(
        "bio_profile_pred.yaml"
    )
    raw = yaml.safe_load(resource.read_text(encoding="utf-8"))
    return BioProfileGradingConfig.from_mapping(raw)


__all__ = [
    "SUPPORTED_PROFILE_BASELINES",
    "BioProfileGradingConfig",
    "ProfileMetricConfig",
    "canonical_digest",
    "load_packaged_profile_grading_config",
]
