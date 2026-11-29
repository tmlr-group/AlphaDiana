"""Public Math benchmark data, independent of execution and workflow records."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class MathTask:
    """One public benchmark problem and its immutable JSON provenance."""

    input_id: str
    problem: str
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.input_id, str) or not self.input_id.strip():
            raise ValueError("input_id must be a non-empty string")
        if not isinstance(self.problem, str) or not self.problem.strip():
            raise ValueError("problem must be a non-empty string")
        if not isinstance(self.metadata, Mapping):
            raise TypeError("metadata must be a mapping")
        object.__setattr__(self, "metadata", _freeze_metadata(self.metadata, "metadata"))


def bind_math_task(value: Any) -> MathTask:
    """Validate a task-shaped input, including historical WorkflowInput callers."""

    if isinstance(value, MathTask):
        return value
    try:
        input_id = value.input_id
        problem = value.problem
        metadata = value.metadata
    except AttributeError as exc:
        raise TypeError("task must provide input_id, problem, and metadata") from exc
    return MathTask(input_id=input_id, problem=problem, metadata=metadata)


def metadata_record(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Copy validated task metadata into mutable, JSON-serializable containers."""

    return {key: _metadata_value(value) for key, value in metadata.items()}


def _metadata_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return metadata_record(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_metadata_value(item) for item in value]
    return value


class _FrozenMetadata(dict[str, Any]):
    """Immutable task metadata that preserves JSON and copy interoperability."""

    @staticmethod
    def _immutable(*_args: object, **_kwargs: object) -> None:
        raise TypeError("Math task metadata does not support mutation")

    __delitem__ = _immutable
    __ior__ = _immutable
    __setitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable

    def __copy__(self) -> _FrozenMetadata:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> _FrozenMetadata:
        return self


def _freeze_metadata(value: Any, path: str) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain NaN or infinity")
        return value
    if isinstance(value, Mapping):
        frozen = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} keys must be strings")
            frozen[key] = _freeze_metadata(item, f"{path}.{key}")
        return _FrozenMetadata(frozen)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return tuple(_freeze_metadata(item, f"{path}[{index}]") for index, item in enumerate(value))
    raise ValueError(f"{path} must contain only JSON-compatible values")
