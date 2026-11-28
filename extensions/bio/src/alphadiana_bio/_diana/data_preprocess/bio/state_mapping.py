"""Versioned public STATE source, axis, split-membership, and release-file contracts."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)

if TYPE_CHECKING:
    from alphacore.environments.bio.state_model import StateModelSpec

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_CELL_CONTEXTS = ("k562", "rpe1", "hepg2", "jurkat")
_PUBLIC_MAPPING_ROOT = Path(__file__).resolve().parent / "public_mappings"
_RELEASE_PINS_PATH = (
    Path(__file__).resolve().parent / "state_release_pins" / "state-release-pins.json"
)
_GIT_REVISION = re.compile(r"^[0-9a-f]{40}$")
_STRICT_FROZEN = ConfigDict(
    extra="forbid", frozen=True, strict=True, allow_inf_nan=False
)


def _require_non_empty(value: str, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_sha256_hex(value: str, *, field_name: str) -> str:
    if not isinstance(value, str) or _SHA256_HEX.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be 64 lowercase hexadecimal characters")
    return value


def _canonical_digest(payload: dict[str, Any]) -> str:
    """SHA-256 of a recursively sorted JSON encoding of a canonical object."""

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _ordered_axis_digest(values: tuple[str, ...]) -> str:
    encoded = json.dumps(
        values,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class StatePublicSource(BaseModel):
    """Immutable public-data source used to reconstruct a mapping."""

    model_config = _STRICT_FROZEN

    repository: str
    revision: str
    immutable_url: str
    files: dict[str, str]

    @field_validator("repository", "revision", "immutable_url")
    @classmethod
    def _non_empty(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, field_name=info.field_name)

    @field_validator("files")
    @classmethod
    def _file_digests(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("files must contain at least one public source object")
        for name, digest in value.items():
            _require_non_empty(name, field_name="files key")
            _require_sha256_hex(digest, field_name=f"files[{name!r}]")
        return value


class StateSplitMembership(BaseModel):
    """Perturbation membership for one public cell context."""

    model_config = _STRICT_FROZEN

    train: tuple[str, ...]
    validation: tuple[str, ...]
    test: tuple[str, ...]

    @field_validator("train", "validation", "test", mode="before")
    @classmethod
    def _tuple_from_json(cls, value: Any) -> Any:
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def _disjoint_unique_memberships(self) -> StateSplitMembership:
        named = {
            "train": self.train,
            "validation": self.validation,
            "test": self.test,
        }
        for name, values in named.items():
            if any(not value for value in values) or len(values) != len(set(values)):
                raise ValueError(
                    f"{name} perturbations must be unique non-empty strings"
                )
        if any(
            set(named[left]) & set(named[right])
            for left, right in (
                ("train", "validation"),
                ("train", "test"),
                ("validation", "test"),
            )
        ):
            raise ValueError(
                "train, validation, and test perturbations must be disjoint"
            )
        return self


class StatePublicMapping(BaseModel):
    """Resolvable public identities and split membership for one model spec."""

    model_config = _STRICT_FROZEN

    schema_version: Literal[1]
    model_id: str
    mode: Literal["fewshot", "zero-shot"]
    cell_context: Literal["k562", "rpe1", "hepg2", "jurkat"]
    input_type: Literal["X_hvg"]
    source: StatePublicSource
    perturbation_axis: tuple[str, ...]
    gene_axis: tuple[str, ...]
    split_membership: dict[str, StateSplitMembership]

    @field_validator("model_id")
    @classmethod
    def _model_id(cls, value: str) -> str:
        return _require_non_empty(value, field_name="model_id")

    @field_validator("perturbation_axis", "gene_axis", mode="before")
    @classmethod
    def _axis_tuple_from_json(cls, value: Any) -> Any:
        return tuple(value) if isinstance(value, list) else value

    @field_validator("perturbation_axis", "gene_axis")
    @classmethod
    def _ordered_axis(cls, value: tuple[str, ...], info: Any) -> tuple[str, ...]:
        if (
            not value
            or any(not item for item in value)
            or len(value) != len(set(value))
        ):
            raise ValueError(f"{info.field_name} must contain unique non-empty strings")
        return value

    @field_validator("split_membership")
    @classmethod
    def _split_contexts(
        cls, value: dict[str, StateSplitMembership]
    ) -> dict[str, StateSplitMembership]:
        if set(value) != set(_CELL_CONTEXTS):
            raise ValueError(f"split_membership must cover exactly {_CELL_CONTEXTS}")
        return value

    @model_validator(mode="after")
    def _identity_is_consistent(self) -> StatePublicMapping:
        mode_id = "fewshot" if self.mode == "fewshot" else "zeroshot"
        expected_id = f"state-{mode_id}-{self.cell_context}"
        if self.model_id != expected_id:
            raise ValueError(f"model_id must be {expected_id!r}")
        axis = set(self.perturbation_axis)
        for context, membership in self.split_membership.items():
            unknown = (
                set(membership.train)
                | set(membership.validation)
                | set(membership.test)
            ) - axis
            if unknown:
                raise ValueError(
                    f"split_membership[{context!r}] contains perturbations outside the model axis"
                )
        return self

    @property
    def digest(self) -> str:
        return _canonical_digest(self.model_dump(mode="json"))


def load_state_public_mapping(
    model_spec: StateModelSpec,
    *,
    mapping_root: str | Path = _PUBLIC_MAPPING_ROOT,
) -> StatePublicMapping:
    """Resolve and verify the content-addressed public mapping for ``model_spec``."""

    path = Path(mapping_root) / f"sha256-{model_spec.public_mapping_digest}.json"
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"STATE public mapping is missing or a symlink: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        mapping = StatePublicMapping.model_validate(payload)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"invalid STATE public mapping: {exc}") from exc
    if mapping.digest != model_spec.public_mapping_digest:
        raise ValueError(
            "public mapping digest mismatch: "
            f"declared={model_spec.public_mapping_digest}, computed={mapping.digest}"
        )
    expected = (model_spec.id, model_spec.mode, model_spec.cell_context)
    actual = (mapping.model_id, mapping.mode, mapping.cell_context)
    if actual != expected:
        raise ValueError(
            f"public mapping identity mismatch: expected={expected}, actual={actual}"
        )
    if (
        _ordered_axis_digest(mapping.perturbation_axis)
        != model_spec.perturbation_axis_digest
    ):
        raise ValueError("public mapping perturbation axis digest mismatch")
    if _ordered_axis_digest(mapping.gene_axis) != model_spec.gene_axis_digest:
        raise ValueError("public mapping gene axis digest mismatch")
    return mapping


class StateReleasePin(BaseModel):
    """Reviewed release-file digests for one STATE model and checkpoint."""

    model_config = _STRICT_FROZEN

    model_id: str
    checkpoint_sha256: str
    repository: str
    revision: str
    path: str
    adata_pred_sha256: str
    adata_real_sha256: str

    @field_validator("repository", "path")
    @classmethod
    def _non_empty(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, field_name=info.field_name)

    @field_validator("checkpoint_sha256", "adata_pred_sha256", "adata_real_sha256")
    @classmethod
    def _sha256(cls, value: str, info: Any) -> str:
        return _require_sha256_hex(value, field_name=info.field_name)

    @field_validator("revision")
    @classmethod
    def _revision(cls, value: str) -> str:
        if _GIT_REVISION.fullmatch(value) is None:
            raise ValueError("revision must be a full lowercase Git commit")
        return value

    @model_validator(mode="after")
    def _identity_is_consistent(self) -> StateReleasePin:
        # A release directory such as "fewshot/k562" serves "state-fewshot-k562".
        if self.model_id != "state-" + self.path.replace("/", "-"):
            raise ValueError(f"model_id {self.model_id!r} does not match path {self.path!r}")
        return self


class StateReleasePins(BaseModel):
    """Packaged inventory of reviewed STATE release-file digests."""

    model_config = _STRICT_FROZEN

    schema_version: Literal[1]
    releases: tuple[StateReleasePin, ...]

    @field_validator("releases", mode="before")
    @classmethod
    def _tuple_from_json(cls, value: Any) -> Any:
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def _unique_checkpoints(self) -> StateReleasePins:
        checkpoints = [release.checkpoint_sha256 for release in self.releases]
        if not checkpoints or len(checkpoints) != len(set(checkpoints)):
            raise ValueError("releases must pin unique checkpoints")
        return self


def load_state_release_pins(
    model_spec: StateModelSpec,
    *,
    pins_path: str | Path = _RELEASE_PINS_PATH,
) -> StateReleasePin:
    """Return the reviewed release digests for ``model_spec`` and its checkpoint.

    Pins are keyed by model id and checkpoint digest, so a different checkpoint
    never reuses another model's release-file digests.
    """

    path = Path(pins_path)
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"STATE release pins are missing or a symlink: {path}")
    try:
        pins = StateReleasePins.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"invalid STATE release pins: {exc}") from exc
    for release in pins.releases:
        if (release.model_id, release.checkpoint_sha256) == (
            model_spec.id,
            model_spec.checkpoint_sha256,
        ):
            return release
    raise ValueError(
        "no reviewed STATE release pins for model "
        f"{model_spec.id!r} with checkpoint {model_spec.checkpoint_sha256}"
    )


StatePublicSource.model_rebuild()
StateSplitMembership.model_rebuild()
StatePublicMapping.model_rebuild()
StateReleasePin.model_rebuild()
StateReleasePins.model_rebuild()

__all__ = [
    "StatePublicSource",
    "StateSplitMembership",
    "StatePublicMapping",
    "StateReleasePin",
    "StateReleasePins",
    "load_state_public_mapping",
    "load_state_release_pins",
]
