"""Provider-neutral contracts for reference-free measurement.

The measurement agent sees a task, a solver's answer, and a *public* solver
trajectory.  It never receives evaluator gold, scorer output, or evaluator
metadata.  This module owns that information boundary and deliberately keeps
the contract independent of the Pi runtime.  Pi and a direct model call both
produce :class:`JudgmentResult` records here.

There are two related but separate boundaries:

* :func:`project_solver_record` is an adapter for a raw Diana result row.  It
  selects solver-visible fields and drops the fields that belong to the
  evaluator.  It is intentionally permissive about extra raw columns because
  native result schemas contain provider-specific columns.
* :class:`JudgmentRequest.from_dict` is the execution boundary.  It is strict:
  unknown fields, protected fields, and unknown nested trajectory fields are
  rejected before a provider is called.

All records are frozen and nested values are copied into immutable containers.
The ``to_dict``/``from_dict`` pair is the wire format used by the Pi worker.
No evaluation engine or improver import is required at module import
time; the latter is loaded by the observation adapter only when projection is
requested.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from alphacore.immutable import FrozenMapping, freeze_mapping

MEASUREMENT_CONTRACT_SCHEMA = "alphahebe.diana-measurement.v1"
JUDGMENT_OUTPUT_SCHEMA = "alphahebe.diana-judgment-output.v1"
VALIDITY_VALID = "valid"
VALIDITY_INVALID = "invalid"

JUDGMENT_VERDICTS = frozenset({"correct", "incorrect"})
ANSWER_TYPES = frozenset({"multipleChoice", "exactMatch"})
MEASUREMENT_SCOPES = frozenset({"development", "calibration", "holdout"})
INVALID_REASONS = frozenset(
    {
        "parse_failure",
        "timeout",
        "provider_error",
        "pi_runtime_error",
        "protocol_violation",
        "cannot_determine",
        "request_rejected",
    }
)

# These are evaluator-owned values.  The names are checked recursively for a
# request because a nested metadata object must not become a side channel.
PROTECTED_FIELD_NAMES = frozenset(
    {
        "answer",
        "correct",
        "expected",
        "gold",
        "ground_truth",
        "label",
        "reference",
        "reference_answer",
        "reference_solution",
        "score",
        "scorer",
        "scorer_config",
        "scorer_metadata",
        "scorer_rationale",
        "evaluation_metadata",
        "evaluator_metadata",
        "credentials",
        "scorer_credentials",
        "heldout",
        "holdout",
        "promotion",
    }
)

REQUEST_FIELDS = frozenset(
    {
        "schema_version",
        "dataset_revision",
        "task_id",
        "sample_index",
        "problem",
        "answer_type",
        "scope",
        "attachment_refs",
        "solver_final_answer",
        "solver_trajectory",
        "solver_trajectory_ref",
        "solver_record_digest",
        "solver_id",
    }
)

JUDGMENT_RESULT_FIELDS = frozenset(
    {
        "schema_version",
        "sample_id",
        "execution_id",
        "valid",
        "verdict",
        "invalid_reason",
        "error",
        "rationale",
        "evidence",
        "judge_identity",
        "usage",
        "trace_ref",
    }
)

IDENTITY_FIELDS = frozenset(
    {
        "model",
        "reasoning",
        "instructions_digest",
        "pi_version",
        "image_digest",
        "dataset_revision",
        "item_id",
        "solver_record_digest",
        "arm",
        "runtime_policy_digest",
        "extension_digest",
    }
)
_REQUIRED_IDENTITY_FIELDS = IDENTITY_FIELDS - {
    "arm",
    "runtime_policy_digest",
    "extension_digest",
}

USAGE_FIELDS = frozenset(
    {
        "prompt_tokens",
        "completion_tokens",
        "model_calls",
        "tool_calls",
        "wall_seconds",
    }
)

# Normalized Diana ``alphadiana_trace.v1`` steps.  Tool input and output are
# free-form JSON by nature, but protected names are still rejected recursively.
TRAJECTORY_STEP_FIELDS = frozenset(
    {"role", "type", "content", "thinking", "tool_calls", "tool_results"}
)
TOOL_CALL_FIELDS = frozenset({"id", "tool", "input"})
TOOL_RESULT_FIELDS = frozenset({"tool_use_id", "content", "is_error"})

_DIGEST = re.compile(r"^(?:[0-9a-f]{64}|sha256:[0-9a-f]{64})$")
_SOLVER_TRAJECTORY_REF = re.compile(r"^solver://sha256/[0-9a-f]{64}$")
_MISSING = object()


class MeasurementContractError(ValueError):
    """Base error for a request/result that cannot cross the boundary."""


class RequestValidationError(MeasurementContractError):
    """Raised when a provider request contains undeclared or protected data."""


class ProtectedFieldError(RequestValidationError):
    """Raised when evaluator-owned information is supplied to a judge."""


class ProtectedMeasurementError(MeasurementContractError):
    """Raised when a calibration result is about to enter improver history."""


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_digest(value: object, name: str) -> str:
    _require_text(value, name)
    if not _DIGEST.fullmatch(value):
        raise ValueError(f"{name} must be a SHA-256 digest")
    return value


def _require_sequence(value: object, name: str) -> tuple:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        raise TypeError(f"{name} must be a sequence, not a string or scalar")
    return tuple(value)


def _reject_unknown(value: Mapping[str, object], allowed: frozenset[str], path: str) -> None:
    unknown = set(value) - allowed
    if unknown:
        raise RequestValidationError(
            f"{path} contains undeclared field(s): {sorted(str(item) for item in unknown)}"
        )


def _reject_protected_keys(value: object, *, path: str) -> None:
    """Reject protected names in arbitrary nested JSON values."""

    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str) and key.lower() in PROTECTED_FIELD_NAMES:
                raise ProtectedFieldError(f"{path}.{key} is evaluator-owned and cannot be sent")
            _reject_protected_keys(item, path=f"{path}.{key}")
    elif isinstance(value, (tuple, list)):
        for index, item in enumerate(value):
            _reject_protected_keys(item, path=f"{path}[{index}]")


def _json_value(value: object, *, path: str = "value") -> object:
    """Validate and convert a JSON-compatible value into immutable containers."""

    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain NaN or infinity")
        return value
    if isinstance(value, FrozenMapping) or isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError(f"{path} mapping keys must be strings")
        return freeze_mapping(
            {key: _json_value(item, path=f"{path}.{key}") for key, item in value.items()}
        )
    if isinstance(value, (tuple, list)):
        return tuple(_json_value(item, path=f"{path}[{index}]") for index, item in enumerate(value))
    raise TypeError(f"{path} contains unsupported {type(value).__name__}")


def _plain(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_plain(item) for item in value)
    return value


def _digest(value: object) -> str:
    encoded = json.dumps(
        _plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_trajectory(value: object, *, strict: bool = True) -> tuple[Mapping[str, object], ...]:
    steps = _require_sequence(value, "solver_trajectory")
    normalized: list[Mapping[str, object]] = []
    for index, raw_step in enumerate(steps):
        if not isinstance(raw_step, Mapping):
            raise TypeError(f"solver_trajectory[{index}] must be a mapping")
        if strict:
            _reject_unknown(raw_step, TRAJECTORY_STEP_FIELDS, f"solver_trajectory[{index}]")
        _reject_protected_keys(raw_step, path=f"solver_trajectory[{index}]")
        step_type = raw_step.get("type", "message")
        role = raw_step.get("role", "assistant")
        if not isinstance(step_type, str) or not step_type.strip():
            raise ValueError(f"solver_trajectory[{index}].type must be non-empty")
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"solver_trajectory[{index}].role must be non-empty")
        calls = raw_step.get("tool_calls", ())
        results = raw_step.get("tool_results", ())
        if calls is not None:
            calls = _validate_tool_calls(calls, index)
        if results is not None:
            results = _validate_tool_results(results, index)
        projected = dict(raw_step)
        projected["type"] = step_type
        projected["role"] = role
        if "tool_calls" in projected:
            projected["tool_calls"] = calls
        if "tool_results" in projected:
            projected["tool_results"] = results
        normalized.append(_json_value(projected, path=f"solver_trajectory[{index}]"))
    return tuple(normalized)


def _validate_tool_calls(value: object, index: int) -> tuple[Mapping[str, object], ...]:
    calls = _require_sequence(value, f"solver_trajectory[{index}].tool_calls")
    output: list[Mapping[str, object]] = []
    for call_index, raw_call in enumerate(calls):
        if not isinstance(raw_call, Mapping):
            raise TypeError(
                f"solver_trajectory[{index}].tool_calls[{call_index}] must be a mapping"
            )
        path = f"solver_trajectory[{index}].tool_calls[{call_index}]"
        _reject_unknown(raw_call, TOOL_CALL_FIELDS, path)
        _reject_protected_keys(raw_call, path=path)
        output.append(_json_value(raw_call, path=path))
    return tuple(output)


def _validate_tool_results(value: object, index: int) -> tuple[Mapping[str, object], ...]:
    results = _require_sequence(value, f"solver_trajectory[{index}].tool_results")
    output: list[Mapping[str, object]] = []
    for result_index, raw_result in enumerate(results):
        if not isinstance(raw_result, Mapping):
            raise TypeError(
                f"solver_trajectory[{index}].tool_results[{result_index}] must be a mapping"
            )
        path = f"solver_trajectory[{index}].tool_results[{result_index}]"
        _reject_unknown(raw_result, TOOL_RESULT_FIELDS, path)
        _reject_protected_keys(raw_result, path=path)
        output.append(_json_value(raw_result, path=path))
    return tuple(output)


@dataclass(frozen=True, slots=True)
class MeasurementUsage:
    """Usage reported by one measurement call; ``None`` means unavailable."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    model_calls: int | None = None
    tool_calls: int | None = None
    wall_seconds: float | None = None

    def __post_init__(self) -> None:
        for name in ("prompt_tokens", "completion_tokens", "model_calls", "tool_calls"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise TypeError(f"{name} must be an integer or None")
            if value is not None and value < 0:
                raise ValueError(f"{name} must be non-negative or None")
        value = self.wall_seconds
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("wall_seconds must be finite and non-negative or None")

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> MeasurementUsage:
        if value is None:
            return cls()
        if not isinstance(value, Mapping):
            raise TypeError("usage must be a mapping")
        _reject_unknown(value, USAGE_FIELDS, "usage")
        return cls(**dict(value))

    def to_dict(self) -> dict[str, object]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "wall_seconds": self.wall_seconds,
        }


@dataclass(frozen=True, slots=True)
class JudgeIdentity:
    """Frozen identity of the judge and the exact sample it saw."""

    model: str
    reasoning: str | Mapping[str, object]
    instructions_digest: str
    pi_version: str
    image_digest: str
    dataset_revision: str
    item_id: str
    solver_record_digest: str
    arm: str = "pi"
    runtime_policy_digest: str | None = None
    extension_digest: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.model, "model")
        if isinstance(self.reasoning, str):
            _require_text(self.reasoning, "reasoning")
        elif isinstance(self.reasoning, Mapping):
            object.__setattr__(self, "reasoning", _json_value(self.reasoning, path="reasoning"))
        else:
            raise TypeError("reasoning must be text or a JSON mapping")
        _require_digest(self.instructions_digest, "instructions_digest")
        _require_text(self.pi_version, "pi_version")
        _require_digest(self.image_digest, "image_digest")
        _require_text(self.dataset_revision, "dataset_revision")
        _require_text(self.item_id, "item_id")
        _require_digest(self.solver_record_digest, "solver_record_digest")
        if self.arm not in {"pi", "direct"}:
            raise ValueError("arm must be 'pi' or 'direct'")
        for name in ("runtime_policy_digest", "extension_digest"):
            value = getattr(self, name)
            if value is not None:
                _require_digest(value, name)

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> JudgeIdentity:
        if not isinstance(value, Mapping):
            raise TypeError("judge_identity must be a mapping")
        _reject_unknown(value, IDENTITY_FIELDS, "judge_identity")
        missing = _REQUIRED_IDENTITY_FIELDS - set(value)
        if missing:
            raise ValueError(f"judge_identity misses required fields: {sorted(missing)}")
        return cls(**dict(value))

    def to_dict(self) -> dict[str, object]:
        return {
            "model": self.model,
            "reasoning": _plain(self.reasoning),
            "instructions_digest": self.instructions_digest,
            "pi_version": self.pi_version,
            "image_digest": self.image_digest,
            "dataset_revision": self.dataset_revision,
            "item_id": self.item_id,
            "solver_record_digest": self.solver_record_digest,
            "arm": self.arm,
            "runtime_policy_digest": self.runtime_policy_digest,
            "extension_digest": self.extension_digest,
        }

    @property
    def model_id(self) -> str:
        """Compatibility spelling for callers that call the model a model ID."""

        return self.model

    @property
    def reasoning_settings(self) -> str | Mapping[str, object]:
        return self.reasoning

    @property
    def instruction_digest(self) -> str:
        return self.instructions_digest

    @property
    def pi_image_digest(self) -> str:
        return self.image_digest


@dataclass(frozen=True, slots=True)
class JudgmentRequest:
    """Strict public input supplied to a reference-free judge."""

    dataset_revision: str
    task_id: str
    sample_index: int
    problem: str
    answer_type: str
    solver_final_answer: str
    # Calibration is the safe default.  A development producer must declare
    # that scope explicitly before an item-level result can reach improver
    # history; scope is part of the immutable request digest.
    scope: str = "calibration"
    attachment_refs: tuple[str, ...] = ()
    solver_trajectory: tuple[Mapping[str, object], ...] = ()
    solver_trajectory_ref: str | None = None
    solver_record_digest: str | None = None
    solver_id: str | None = None
    schema_version: str = MEASUREMENT_CONTRACT_SCHEMA

    def __post_init__(self) -> None:
        for name in ("dataset_revision", "task_id", "problem", "schema_version"):
            _require_text(getattr(self, name), name)
        if not isinstance(self.solver_final_answer, str):
            raise TypeError("solver_final_answer must be text")
        if self.schema_version != MEASUREMENT_CONTRACT_SCHEMA:
            raise ValueError(f"unsupported schema_version {self.schema_version!r}")
        if self.answer_type not in ANSWER_TYPES:
            raise ValueError(f"answer_type must be one of {sorted(ANSWER_TYPES)}")
        if self.scope not in MEASUREMENT_SCOPES:
            raise ValueError(f"scope must be one of {sorted(MEASUREMENT_SCOPES)}")
        if isinstance(self.sample_index, bool) or not isinstance(self.sample_index, int):
            raise TypeError("sample_index must be an integer")
        if self.sample_index < 0:
            raise ValueError("sample_index must be non-negative")
        if self.solver_trajectory_ref is not None:
            _require_text(self.solver_trajectory_ref, "solver_trajectory_ref")
            if not _SOLVER_TRAJECTORY_REF.fullmatch(self.solver_trajectory_ref):
                raise ValueError(
                    "solver_trajectory_ref must be a content-addressed solver://sha256 reference"
                )
        if self.solver_id is not None:
            _require_text(self.solver_id, "solver_id")
        refs = _require_sequence(self.attachment_refs, "attachment_refs")
        for ref in refs:
            _require_text(ref, "attachment reference")
        if len(set(refs)) != len(refs):
            raise ValueError("attachment_refs must be unique")
        object.__setattr__(self, "attachment_refs", refs)
        trajectory = _validate_trajectory(self.solver_trajectory)
        object.__setattr__(self, "solver_trajectory", trajectory)
        public = self._public_dict()
        calculated = _digest(public)
        if self.solver_record_digest is None:
            object.__setattr__(self, "solver_record_digest", calculated)
        else:
            _require_digest(self.solver_record_digest, "solver_record_digest")
            if self.solver_record_digest != calculated:
                raise ValueError("solver_record_digest does not match the request payload")

    @property
    def sample_id(self) -> str:
        return f"{self.task_id}:{self.sample_index}"

    @property
    def item_id(self) -> str:
        return self.task_id

    @property
    def task(self) -> str:
        return self.problem

    @property
    def final_answer(self) -> str:
        return self.solver_final_answer

    @property
    def trajectory(self) -> tuple[Mapping[str, object], ...]:
        return self.solver_trajectory

    def _public_dict(self) -> dict[str, object]:
        return {
            "dataset_revision": self.dataset_revision,
            "task_id": self.task_id,
            "sample_index": self.sample_index,
            "problem": self.problem,
            "answer_type": self.answer_type,
            "scope": self.scope,
            "attachment_refs": list(self.attachment_refs),
            "solver_final_answer": self.solver_final_answer,
            "solver_trajectory": _plain(self.solver_trajectory),
            "solver_trajectory_ref": self.solver_trajectory_ref,
            "solver_id": self.solver_id,
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            **self._public_dict(),
            "solver_record_digest": self.solver_record_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> JudgmentRequest:
        if not isinstance(value, Mapping):
            raise TypeError("judgment request must be a mapping")
        _reject_unknown(value, REQUEST_FIELDS, "judgment request")
        _reject_protected_keys(value, path="judgment request")
        required = REQUEST_FIELDS - {
            "schema_version",
            "scope",
            "attachment_refs",
            "solver_trajectory",
            "solver_trajectory_ref",
            "solver_record_digest",
            "solver_id",
        }
        missing = required - set(value)
        if missing:
            raise RequestValidationError(
                f"judgment request misses required fields: {sorted(missing)}"
            )
        return cls(**dict(value))

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(
            self.to_dict(), sort_keys=True, indent=indent, ensure_ascii=False, allow_nan=False
        )


@dataclass(frozen=True, slots=True)
class JudgmentResult:
    """A binary verdict or an explicitly invalid measurement."""

    sample_id: str
    valid: bool
    verdict: str | None
    rationale: str
    evidence: tuple[str, ...]
    judge_identity: JudgeIdentity
    usage: MeasurementUsage = field(default_factory=MeasurementUsage)
    invalid_reason: str | None = None
    error: str | None = None
    execution_id: str | None = None
    trace_ref: str | None = None
    schema_version: str = MEASUREMENT_CONTRACT_SCHEMA

    def __post_init__(self) -> None:
        _require_text(self.sample_id, "sample_id")
        _require_text(self.rationale, "rationale")
        _require_text(self.schema_version, "schema_version")
        if self.schema_version != MEASUREMENT_CONTRACT_SCHEMA:
            raise ValueError(f"unsupported schema_version {self.schema_version!r}")
        if not isinstance(self.valid, bool):
            raise TypeError("valid must be a boolean")
        if not isinstance(self.judge_identity, JudgeIdentity):
            raise TypeError("judge_identity must be a JudgeIdentity")
        if not isinstance(self.usage, MeasurementUsage):
            raise TypeError("usage must be MeasurementUsage")
        evidence = _require_sequence(self.evidence, "evidence")
        for item in evidence:
            _require_text(item, "evidence reference")
        object.__setattr__(self, "evidence", evidence)
        if self.execution_id is not None:
            _require_text(self.execution_id, "execution_id")
        if self.trace_ref is not None:
            _require_text(self.trace_ref, "trace_ref")
        if self.error is not None:
            _require_text(self.error, "error")
        if self.valid:
            if self.verdict not in JUDGMENT_VERDICTS:
                raise ValueError(
                    f"valid judgment verdict must be one of {sorted(JUDGMENT_VERDICTS)}"
                )
            if self.invalid_reason is not None or self.error is not None:
                raise ValueError("valid judgment cannot carry an invalid reason or error")
        else:
            if self.verdict is not None:
                raise ValueError("invalid judgment must not carry a verdict")
            if (
                not isinstance(self.invalid_reason, str)
                or self.invalid_reason not in INVALID_REASONS
            ):
                raise ValueError("invalid judgment requires a known invalid_reason")

    @classmethod
    def invalid(
        cls,
        *,
        sample_id: str,
        identity: JudgeIdentity,
        reason: str,
        error: str | None = None,
        usage: MeasurementUsage | None = None,
        execution_id: str | None = None,
        trace_ref: str | None = None,
    ) -> JudgmentResult:
        _require_text(reason, "invalid reason")
        return cls(
            sample_id=sample_id,
            valid=False,
            verdict=None,
            rationale="The measurement did not produce a usable binary verdict.",
            evidence=(),
            judge_identity=identity,
            usage=usage or MeasurementUsage(),
            invalid_reason=reason,
            error=error,
            execution_id=execution_id,
            trace_ref=trace_ref,
        )

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> JudgmentResult:
        if not isinstance(value, Mapping):
            raise TypeError("judgment result must be a mapping")
        _reject_unknown(value, JUDGMENT_RESULT_FIELDS, "judgment result")
        _reject_protected_keys(value, path="judgment result")
        missing = {
            "sample_id",
            "valid",
            "verdict",
            "rationale",
            "evidence",
            "judge_identity",
        } - set(value)
        if missing:
            raise ValueError(f"judgment result misses required fields: {sorted(missing)}")
        fields = dict(value)
        fields["judge_identity"] = JudgeIdentity.from_dict(fields["judge_identity"])
        fields["usage"] = MeasurementUsage.from_mapping(fields.get("usage"))
        return cls(**fields)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "sample_id": self.sample_id,
            "execution_id": self.execution_id,
            "valid": self.valid,
            "verdict": self.verdict,
            "invalid_reason": self.invalid_reason,
            "error": self.error,
            "rationale": self.rationale,
            "evidence": list(self.evidence),
            "judge_identity": self.judge_identity.to_dict(),
            "usage": self.usage.to_dict(),
            "trace_ref": self.trace_ref,
        }

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(
            self.to_dict(), sort_keys=True, indent=indent, ensure_ascii=False, allow_nan=False
        )


def parse_judgment_output(
    raw_output: object,
    *,
    sample_id: str,
    identity: JudgeIdentity,
    usage: MeasurementUsage | None = None,
    execution_id: str | None = None,
    trace_ref: str | None = None,
) -> JudgmentResult:
    """Parse exactly ``{"verdict", "rationale", "evidence"}`` JSON.

    Parsing and protocol failures return an invalid result so callers cannot
    accidentally turn an unavailable judge into a zero or ``incorrect``.
    ``cannot determine`` is classified separately to make the invalid-rate
    report auditable.
    """

    try:
        if isinstance(raw_output, (bytes, bytearray)):
            raw_output = bytes(raw_output).decode("utf-8")
        if not isinstance(raw_output, str):
            raise TypeError("judge output must be UTF-8 JSON text")
        if not raw_output.strip():
            raise json.JSONDecodeError("judge output is empty", raw_output, 0)

        def reject_constant(value: str) -> object:
            raise ValueError(f"non-finite JSON constant {value!r}")

        payload = json.loads(
            raw_output,
            parse_constant=reject_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
        if not isinstance(payload, Mapping):
            raise ValueError("judge output must be a JSON object")
        _reject_unknown(payload, frozenset({"verdict", "rationale", "evidence"}), "judge output")
        if set(payload) != {"verdict", "rationale", "evidence"}:
            raise ValueError("judge output must contain verdict, rationale and evidence")
        verdict = payload["verdict"]
        if not isinstance(verdict, str) or verdict not in JUDGMENT_VERDICTS:
            reason = (
                "cannot_determine"
                if str(verdict).strip().lower() == "cannot determine"
                else "protocol_violation"
            )
            return JudgmentResult.invalid(
                sample_id=sample_id,
                identity=identity,
                reason=reason,
                error=f"unsupported verdict {verdict!r}",
                usage=usage,
                execution_id=execution_id,
                trace_ref=trace_ref,
            )
        rationale = payload["rationale"]
        evidence = payload["evidence"]
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("rationale must be non-empty text")
        if not isinstance(evidence, list) or any(
            not isinstance(item, str) or not item.strip() for item in evidence
        ):
            raise ValueError("evidence must be a list of non-empty strings")
        return JudgmentResult(
            sample_id=sample_id,
            valid=True,
            verdict=verdict,
            rationale=rationale,
            evidence=tuple(evidence),
            judge_identity=identity,
            usage=usage or MeasurementUsage(),
            execution_id=execution_id,
            trace_ref=trace_ref,
        )
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
        RequestValidationError,
    ) as exc:
        reason = (
            "parse_failure"
            if isinstance(exc, (UnicodeDecodeError, json.JSONDecodeError, TypeError))
            else "protocol_violation"
        )
        return JudgmentResult.invalid(
            sample_id=sample_id,
            identity=identity,
            reason=reason,
            error=str(exc),
            usage=usage,
            execution_id=execution_id,
            trace_ref=trace_ref,
        )


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def validate_judgment_request(value: Mapping[str, object]) -> dict[str, object]:
    """Validate and return a plain copy of a public request payload."""

    return JudgmentRequest.from_dict(value).to_dict()


def judgment_request_digest(value: JudgmentRequest | Mapping[str, object]) -> str:
    """Digest the exact versioned request used by a judge dispatch."""

    request = value if isinstance(value, JudgmentRequest) else JudgmentRequest.from_dict(value)
    return _digest(request.to_dict())


def invalid_judgment(
    reason: str,
    *,
    sample_id: str,
    identity: JudgeIdentity,
    error: str | None = None,
    usage: MeasurementUsage | None = None,
    execution_id: str | None = None,
    trace_ref: str | None = None,
) -> JudgmentResult:
    """Create an invalid result for timeout/provider/Pi failures."""

    if reason not in INVALID_REASONS:
        raise ValueError(f"reason must be one of {sorted(INVALID_REASONS)}")
    return JudgmentResult.invalid(
        sample_id=sample_id,
        identity=identity,
        reason=reason,
        error=error,
        usage=usage,
        execution_id=execution_id,
        trace_ref=trace_ref,
    )


def _project_trajectory(value: object) -> list[dict[str, object]]:
    """Select the solver-visible normalized trace fields from raw steps."""

    if not isinstance(value, (list, tuple)):
        raise TypeError("raw trajectory must be a sequence of step mappings")
    projected: list[dict[str, object]] = []
    for index, raw_step in enumerate(value):
        if not isinstance(raw_step, Mapping):
            raise TypeError(f"raw trajectory step {index} must be a mapping")
        step: dict[str, object] = {}
        for key in TRAJECTORY_STEP_FIELDS:
            if key not in raw_step:
                continue
            if key in {"tool_calls", "tool_results"}:
                items = raw_step[key]
                if not isinstance(items, (list, tuple)):
                    raise TypeError(
                        f"raw trajectory step {index}.{key} must be a sequence of mappings"
                    )
                nested_allowed = TOOL_CALL_FIELDS if key == "tool_calls" else TOOL_RESULT_FIELDS
                nested_items: list[dict[str, object]] = []
                for item_index, item in enumerate(items):
                    if not isinstance(item, Mapping):
                        raise TypeError(
                            f"raw trajectory step {index}.{key}[{item_index}] must be a mapping"
                        )
                    nested: dict[str, object] = {}
                    for nested_key in nested_allowed:
                        if (
                            nested_key in item
                            and str(nested_key).lower() not in PROTECTED_FIELD_NAMES
                        ):
                            nested[nested_key] = _drop_protected(item[nested_key])
                    if not nested:
                        raise RequestValidationError(
                            f"raw trajectory step {index}.{key}[{item_index}] has no "
                            "declared fields"
                        )
                    nested_items.append(nested)
                step[key] = nested_items
            elif str(key).lower() not in PROTECTED_FIELD_NAMES:
                step[key] = _drop_protected(raw_step[key])
        if not step:
            raise RequestValidationError(
                f"raw trajectory step {index} has no declared solver-visible fields"
            )
        if "type" not in step:
            step["type"] = "message"
        if "role" not in step:
            step["role"] = "assistant"
        projected.append(step)
    return projected


def _drop_protected(value: object) -> object:
    if isinstance(value, Mapping):
        return {
            key: _drop_protected(item)
            for key, item in value.items()
            if not isinstance(key, str) or key.lower() not in PROTECTED_FIELD_NAMES
        }
    if isinstance(value, list):
        return [_drop_protected(item) for item in value]
    if isinstance(value, tuple):
        return [_drop_protected(item) for item in value]
    return value


def public_solver_content(value: object) -> object:
    """Copy public solver content without recursively protected evaluator fields."""
    return _drop_protected(value)


def project_solver_record(
    raw_record: Mapping[str, object],
    *,
    dataset_revision: str | None = None,
    solver_trajectory_ref: str | None = None,
    scope: str = "calibration",
) -> JudgmentRequest:
    """Project a native Diana row into a strict judge request.

    Unknown raw columns and evaluator-owned fields are omitted.  The returned
    request is then validated strictly, so a malformed selected field still
    fails before execution.  The digest covers this public projection only;
    evaluator-only columns cannot change a judge identity or leak through it.
    """

    if not isinstance(raw_record, Mapping):
        raise TypeError("raw solver record must be a mapping")
    if scope not in MEASUREMENT_SCOPES:
        raise ValueError(f"scope must be one of {sorted(MEASUREMENT_SCOPES)}")
    task_id = raw_record.get(
        "task_id",
        raw_record.get("item_id", raw_record.get("sample_id")),
    )
    sample_index = raw_record.get("sample_index", 0)
    problem = raw_record.get("problem", raw_record.get("task"))
    final_answer = raw_record.get("predicted", raw_record.get("solver_final_answer"))
    if final_answer is None:
        final_answer = ""
    task_metadata = raw_record.get("task_metadata")
    if not isinstance(task_metadata, Mapping):
        task_metadata = {}
    answer_type = raw_record.get("answer_type") or task_metadata.get("answer_type")
    revision = (
        dataset_revision or raw_record.get("dataset_revision") or task_metadata.get("revision")
    )
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError("dataset_revision is required for solver-record projection")
    if answer_type is None:
        # Native fixture records often carry no benchmark type.  The caller
        # must opt into one of the two supported matching rules explicitly.
        raise ValueError("raw solver record must declare answer_type")

    attachment_refs: list[str] = []
    attachments = raw_record.get("attachments", {})
    if isinstance(attachments, Mapping):
        for name, digest in attachments.items():
            _require_text(name, "attachment name")
            if isinstance(digest, bytes):
                digest = hashlib.sha256(digest).hexdigest()
            elif isinstance(digest, Mapping) and isinstance(digest.get("digest"), str):
                digest = digest["digest"]
            _require_digest(digest, f"attachment {name!r} digest")
            attachment_refs.append(f"{name}#sha256:{digest.removeprefix('sha256:')}")
    elif attachments not in (None, (), []):
        raise TypeError("raw attachments must be a mapping of names to digest references")

    raw_trajectory = raw_record.get("trajectory", _MISSING)
    public = {
        "dataset_revision": revision,
        "task_id": task_id,
        "sample_index": sample_index,
        "problem": problem,
        "answer_type": answer_type,
        "scope": scope,
        "attachment_refs": attachment_refs,
        "solver_final_answer": final_answer,
        "solver_trajectory": (
            [] if raw_trajectory is _MISSING else _project_trajectory(raw_trajectory)
        ),
        # A generic native ``trajectory_ref`` can point at an evaluator trace
        # containing prompts or provider metadata.  Only an explicit safe
        # solver reference may cross this adapter.
        "solver_trajectory_ref": solver_trajectory_ref or raw_record.get("solver_trajectory_ref"),
        "solver_id": raw_record.get("solver_id") or task_metadata.get("solver_id"),
    }
    return JudgmentRequest.from_dict(public)


__all__ = [
    "ANSWER_TYPES",
    "IDENTITY_FIELDS",
    "INVALID_REASONS",
    "JUDGMENT_OUTPUT_SCHEMA",
    "JUDGMENT_RESULT_FIELDS",
    "JUDGMENT_VERDICTS",
    "MEASUREMENT_CONTRACT_SCHEMA",
    "MEASUREMENT_SCOPES",
    "MeasurementContractError",
    "MeasurementUsage",
    "PROTECTED_FIELD_NAMES",
    "public_solver_content",
    "ProtectedFieldError",
    "ProtectedMeasurementError",
    "RequestValidationError",
    "JudgeIdentity",
    "JudgmentRequest",
    "JudgmentResult",
    "invalid_judgment",
    "parse_judgment_output",
    "project_solver_record",
    "judgment_request_digest",
    "validate_judgment_request",
    "VALIDITY_INVALID",
    "VALIDITY_VALID",
]
