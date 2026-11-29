"""Strict Pydantic model specification and canonical digest for profile predictors."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from alphadiana.data_preprocess.bio.profile.contracts import (
    PROFILE_DATASET_IDS,
    Digest,
    NonEmpty,
    canonical_digest,
)

_STRICT_FROZEN = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)


def _validate_json_value(value: Any, *, field_path: str) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{field_path} must be finite")
        return value
    if isinstance(value, list):
        return [_validate_json_value(item, field_path=f"{field_path}[{i}]") for i, item in enumerate(value)]
    if isinstance(value, tuple):
        return [_validate_json_value(item, field_path=f"{field_path}[{i}]") for i, item in enumerate(value)]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"{field_path} keys must be non-empty strings")
            out[key] = _validate_json_value(item, field_path=f"{field_path}.{key}")
        return out
    raise TypeError(f"{field_path} contains unsupported non-JSON type: {type(value).__name__}")


class ProfileModelSpec(BaseModel):
    """Canonical specification for one expression-profile predictor run."""

    model_config = _STRICT_FROZEN

    schema_version: Literal[1] = 1
    id: NonEmpty
    family: NonEmpty
    dataset_id: NonEmpty
    upstream_package: NonEmpty
    upstream_version: NonEmpty
    upstream_commit: NonEmpty
    hyperparameters: dict[str, Any]
    training_seed: int = Field(ge=0)
    split_manifest_digest: Digest
    gene_axis_digest: Digest
    gene_embedding_digest: Digest | None = None
    train_data_digest: Digest
    evaluator_contract_digest: Digest
    license_disposition: NonEmpty
    compute: dict[str, Any]

    @field_validator("hyperparameters", "compute")
    @classmethod
    def _json_mappings(cls, value: dict[str, Any], info: Any) -> dict[str, Any]:
        return _validate_json_value(value, field_path=info.field_name)

    @model_validator(mode="after")
    def _validate_dataset(self) -> ProfileModelSpec:
        if self.dataset_id not in PROFILE_DATASET_IDS:
            raise ValueError(f"unsupported profile dataset_id: {self.dataset_id!r}")
        return self

    @property
    def model_spec_digest(self) -> str:
        """Canonical SHA-256 over sorted compact JSON, mirroring state_models/README.md."""
        return canonical_digest(self.model_dump(mode="json"))

    def to_spec_document(self) -> dict[str, Any]:
        """Serialize with explicit ``model_spec_digest`` verification envelope."""
        return {
            "schema_version": 1,
            "model_spec": self.model_dump(mode="json"),
            "model_spec_digest": self.model_spec_digest,
        }


def save_profile_model_spec(spec: ProfileModelSpec, path: Path) -> str:
    """Write ``spec`` as YAML (`.yaml`/`.yml`) or JSON (`.json`) and return its digest."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    document = spec.to_spec_document()
    suffix = target.suffix.lower()
    if suffix in (".yaml", ".yml"):
        target.write_text(
            yaml.safe_dump(document, sort_keys=True, allow_unicode=False),
            encoding="utf-8",
        )
    elif suffix == ".json":
        target.write_text(
            json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    else:
        raise ValueError(f"unsupported spec extension {suffix!r}; expected .yaml, .yml, or .json")
    return spec.model_spec_digest


def load_profile_model_spec(path: Path) -> ProfileModelSpec:
    """Load a ``ProfileModelSpec`` from YAML or JSON and verify its embedded digest if present."""
    source = Path(path)
    text = source.read_text(encoding="utf-8")
    suffix = source.suffix.lower()
    if suffix in (".yaml", ".yml"):
        raw = yaml.safe_load(text)
    elif suffix == ".json":
        raw = json.loads(text)
    else:
        raise ValueError(f"unsupported spec extension {suffix!r}; expected .yaml, .yml, or .json")

    if not isinstance(raw, dict):
        raise TypeError("profile model spec file must contain a mapping")
    if "model_spec" in raw:
        declared_digest = raw.get("model_spec_digest")
        spec = ProfileModelSpec.model_validate(raw["model_spec"])
        if declared_digest is not None and declared_digest != spec.model_spec_digest:
            raise ValueError(
                "model_spec_digest mismatch: "
                f"declared={declared_digest!r}, computed={spec.model_spec_digest!r}"
            )
        return spec
    return ProfileModelSpec.model_validate(raw)


__all__ = [
    "ProfileModelSpec",
    "load_profile_model_spec",
    "save_profile_model_spec",
]
