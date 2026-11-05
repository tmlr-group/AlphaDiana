"""Native capture identities, wire records and request validation; no transport or trainer."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import copy
import json
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping


SCHEMA = "alphadiana.native-training.v1"

BATCH_SCHEMA = "alphahebe.training-batch.v2"

_LEGACY_BATCH_SCHEMA = "alphadiana.native-training-batch.v1"

REQUEST_SCHEMA = "alphadiana.native-training-request.v1"

MAX_MESSAGE_BYTES = 8 * 1024 * 1024

MAX_CAPTURE_BYTES = 64 * 1024 * 1024

_SHA256 = re.compile(r"[0-9a-f]{64}")

_TRAINING_KEYS = frozenset(
    {
        "enabled",
        "schema",
        "task_id",
        "sample_index",
        "max_calls",
        "finalize_at_budget",
        "require_logprobs",
        "logprob_format",
        "require_policy_attestation",
        "require_model_attestation",
        "proxy_host",
        "sampling_plan",
        "round_id",
        "policy",
        "task_ids",
        "group_size",
        "max_new_tokens",
        "temperature",
        "seed",
        "model_identity",
        "policy_publication",
        "algorithm",
        "chat_template_kwargs",
    }
)


def _nonempty(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")


def _integer(value: object, minimum: int, name: str) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _digest(value: object, name: str) -> None:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{name} must be a lowercase SHA256 digest")


def _json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def _legacy_sampling_plan(value: Mapping[str, Any]) -> dict[str, Any]:
    """Project the shared Hebe sampling fields for cross-repository checks."""

    return {
        key: copy.deepcopy(value[key])
        for key in (
            "round_id",
            "policy",
            "task_ids",
            "group_size",
            "max_new_tokens",
            "temperature",
            "seed",
        )
        if key in value
    }


def _first(value: Mapping[str, Any], *names: str) -> object:
    """Return the first present alias without coercing malformed values."""

    for name in names:
        if name in value:
            return value[name]
    return ""


@dataclass(frozen=True, slots=True)
class PolicyIdentity:
    """Immutable policy component identities supplied by the publisher."""

    weights_digest: str
    tokenizer_digest: str
    chat_template_digest: str

    def __post_init__(self) -> None:
        for name in ("weights_digest", "tokenizer_digest", "chat_template_digest"):
            _digest(getattr(self, name), name)


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    """Serving identity observed at the model boundary.

    The serving endpoint may use a mutable display name, so the tokenizer and
    chat-template digests are retained alongside the model name/revision.  A
    publisher must supply these values in the training request; the proxy also
    checks optional identity fields echoed by the endpoint.
    """

    model_name: str
    model_revision: str
    tokenizer_digest: str
    chat_template_digest: str

    def __post_init__(self) -> None:
        _nonempty(self.model_name, "model_name")
        _nonempty(self.model_revision, "model_revision")
        _digest(self.tokenizer_digest, "tokenizer_digest")
        _digest(self.chat_template_digest, "chat_template_digest")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ModelIdentity":
        if not isinstance(value, Mapping):
            raise TypeError("model_identity must be an object")
        # Accept the short names used by serving manifests while emitting one
        # canonical wire representation.
        return cls(
            _first(value, "model_name", "name", "model"),
            _first(
                value,
                "model_revision",
                "revision",
                "version",
                "model_version",
                "model_id",
            ),
            _first(value, "tokenizer_digest", "tokenizer", "tokenizer_id"),
            _first(
                value,
                "chat_template_digest",
                "chat_template",
                "chat_template_id",
            ),
        )


@dataclass(frozen=True, slots=True)
class SamplingPlan:
    """Hebe-owned identity and bounds for one sampling round."""

    round_id: str
    policy: PolicyIdentity
    task_ids: tuple[str, ...]
    group_size: int
    max_new_tokens: int
    temperature: float
    seed: int
    model_identity: ModelIdentity | None = None
    policy_publication: str = ""
    algorithm: str = "sft"
    chat_template_kwargs: Mapping[str, Any] = field(
        default_factory=lambda: {"enable_thinking": False}
    )

    def __post_init__(self) -> None:
        _nonempty(self.round_id, "round_id")
        if not isinstance(self.policy, PolicyIdentity):
            raise TypeError("policy must be a PolicyIdentity")
        if not isinstance(self.task_ids, (tuple, list)) or not self.task_ids:
            raise ValueError("task_ids must be a nonempty sequence")
        object.__setattr__(self, "task_ids", tuple(self.task_ids))
        for task_id in self.task_ids:
            _nonempty(task_id, "task_id")
        if len(set(self.task_ids)) != len(self.task_ids):
            raise ValueError("task_ids must be unique")
        _integer(self.group_size, 1, "group_size")
        _integer(self.max_new_tokens, 1, "max_new_tokens")
        _integer(self.seed, 0, "seed")
        if (
            type(self.temperature) not in (int, float)
            or not math.isfinite(self.temperature)
            or self.temperature <= 0
        ):
            raise ValueError("temperature must be positive and finite")
        if self.model_identity is not None and not isinstance(self.model_identity, ModelIdentity):
            raise TypeError("model_identity must be a ModelIdentity")
        if self.model_identity is not None and (
            self.policy.tokenizer_digest != self.model_identity.tokenizer_digest
            or self.policy.chat_template_digest != self.model_identity.chat_template_digest
        ):
            raise ValueError("policy and model tokenizer/chat-template identities differ")
        if not isinstance(self.policy_publication, str):
            raise TypeError("policy_publication must be a string")
        if self.policy_publication:
            _nonempty(self.policy_publication, "policy_publication")
        if not isinstance(self.algorithm, str) or self.algorithm not in {"sft", "grpo"}:
            raise ValueError("algorithm must be sft or grpo")
        if not isinstance(self.chat_template_kwargs, Mapping):
            raise TypeError("chat_template_kwargs must be an object")
        normalized_kwargs = {}
        for key, value in self.chat_template_kwargs.items():
            if not isinstance(key, str) or not key.strip():
                raise TypeError("chat_template_kwargs keys must be nonempty strings")
            if type(value) not in (str, bool, int, float):
                raise TypeError("chat_template_kwargs values must be scalars")
            normalized_kwargs[key] = value
        object.__setattr__(self, "chat_template_kwargs", normalized_kwargs)
        if self.algorithm == "grpo" and self.group_size < 2:
            raise ValueError("GRPO requires at least two samples per task")
        if self.algorithm == "grpo" and not self.policy_publication:
            raise ValueError("GRPO requires a policy publication")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SamplingPlan":
        if not isinstance(value, Mapping):
            raise TypeError("sampling_plan must be an object")
        raw_policy = value.get("policy")
        if not isinstance(raw_policy, Mapping):
            raise TypeError("sampling_plan.policy must be an object")
        raw_tasks = value.get("task_ids", ())
        if not isinstance(raw_tasks, (tuple, list)):
            raise TypeError("sampling_plan.task_ids must be a sequence")
        raw_model = value.get("model_identity")
        return cls(
            round_id=value.get("round_id", ""),
            policy=PolicyIdentity(**dict(raw_policy)),
            task_ids=tuple(raw_tasks),
            group_size=value.get("group_size"),
            max_new_tokens=value.get("max_new_tokens"),
            temperature=value.get("temperature"),
            seed=value.get("seed"),
            model_identity=ModelIdentity.from_dict(raw_model) if raw_model is not None else None,
            policy_publication=value.get("policy_publication", ""),
            algorithm=value.get("algorithm", "sft"),
            chat_template_kwargs=value.get("chat_template_kwargs", {"enable_thinking": False}),
        )


@dataclass(frozen=True, slots=True)
class TokenTurn:
    """Native prompt/output IDs and response-aligned training information."""

    prompt_token_ids: tuple[int, ...]
    response_token_ids: tuple[int, ...]
    response_mask: tuple[int, ...]
    behavior_log_probs: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        for name in ("prompt_token_ids", "response_token_ids", "response_mask"):
            values = getattr(self, name)
            if not isinstance(values, (tuple, list)) or not values:
                raise ValueError(f"{name} must be a nonempty sequence")
            object.__setattr__(self, name, tuple(values))
            for value in values:
                _integer(value, 0, name)
        if len(self.response_mask) != len(self.response_token_ids):
            raise ValueError("response_mask must align with response_token_ids")
        if set(self.response_mask) - {0, 1} or not any(self.response_mask):
            raise ValueError("response_mask must be binary with a trainable token")
        if self.behavior_log_probs is not None:
            values = self.behavior_log_probs
            if not isinstance(values, (tuple, list)) or len(values) != len(self.response_mask):
                raise ValueError("behavior_log_probs must align with response_token_ids")
            if any(
                type(value) not in (int, float) or not math.isfinite(value) or value > 0
                for value in values
            ):
                raise ValueError("behavior_log_probs must be finite nonpositive numbers")
            object.__setattr__(self, "behavior_log_probs", tuple(values))


@dataclass(frozen=True, slots=True)
class TrainingCapture:
    """Durable result of one complete native-token episode."""

    round_id: str
    task_id: str
    sample_index: int
    attempt_id: str
    policy: PolicyIdentity
    model_identity: ModelIdentity | None
    turns: tuple[TokenTurn, ...]
    termination_reason: str
    usage: dict[str, int]
    policy_publication: str = ""
    policy_attestation: str = "declared"
    calls: tuple[dict[str, Any], ...] = ()
    evidence_refs: dict[str, str] | None = None
    sampling_plan: dict[str, Any] | None = None

    harness: str = ""

    def __post_init__(self) -> None:
        if self.harness not in {"", "pi", "deepseek_harness"}:
            raise ValueError("Unsupported capture harness identity")
        _nonempty(self.round_id, "round_id")
        _nonempty(self.task_id, "task_id")
        _integer(self.sample_index, 0, "sample_index")
        _nonempty(self.attempt_id, "attempt_id")
        if not isinstance(self.policy, PolicyIdentity):
            raise TypeError("policy must be a PolicyIdentity")
        if self.model_identity is not None and not isinstance(self.model_identity, ModelIdentity):
            raise TypeError("model_identity must be a ModelIdentity")
        if not isinstance(self.turns, (tuple, list)) or not self.turns:
            raise ValueError("turns must be a nonempty sequence")
        if any(not isinstance(turn, TokenTurn) for turn in self.turns):
            raise TypeError("turns must contain TokenTurn records")
        object.__setattr__(self, "turns", tuple(self.turns))
        if not isinstance(self.termination_reason, str) or self.termination_reason not in {
            "eos",
            "token_budget",
        }:
            raise ValueError("unsupported termination reason")
        if not isinstance(self.usage, Mapping):
            raise TypeError("usage must be an object")
        normalized_usage: dict[str, int] = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = self.usage.get(key)
            _integer(value, 0, f"usage.{key}")
            normalized_usage[key] = value
        object.__setattr__(self, "usage", normalized_usage)
        prompt_total = sum(len(turn.prompt_token_ids) for turn in self.turns)
        completion_total = sum(len(turn.response_token_ids) for turn in self.turns)
        if normalized_usage["prompt_tokens"] != prompt_total:
            raise ValueError("usage.prompt_tokens differs from captured prompt IDs")
        if normalized_usage["completion_tokens"] != completion_total:
            raise ValueError("usage.completion_tokens differs from captured response IDs")
        if normalized_usage["total_tokens"] != prompt_total + completion_total:
            raise ValueError("usage.total_tokens differs from captured token IDs")
        if not isinstance(self.policy_publication, str):
            raise TypeError("policy_publication must be a string")
        if not isinstance(self.policy_attestation, str) or self.policy_attestation not in {
            "declared",
            "verified",
        }:
            raise ValueError("unsupported policy attestation state")
        if self.evidence_refs is not None:
            if not isinstance(self.evidence_refs, Mapping) or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in self.evidence_refs.items()
            ):
                raise TypeError("evidence_refs must map names to string references")
            object.__setattr__(self, "evidence_refs", dict(self.evidence_refs))
        if not isinstance(self.calls, (tuple, list)):
            raise TypeError("calls must be a sequence")
        if any(not isinstance(call, Mapping) for call in self.calls):
            raise TypeError("calls must contain objects")
        object.__setattr__(self, "calls", tuple(self.calls))
        if self.sampling_plan is not None:
            if not isinstance(self.sampling_plan, Mapping):
                raise TypeError("sampling_plan must be an object")
            object.__setattr__(self, "sampling_plan", dict(self.sampling_plan))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "harness": self.harness,
            "tokens_native": True,
            "trajectory_complete": True,
            "round_id": self.round_id,
            "task_id": self.task_id,
            "sample_index": self.sample_index,
            "attempt_id": self.attempt_id,
            "policy": asdict(self.policy),
            "model_identity": asdict(self.model_identity) if self.model_identity else None,
            "turns": [asdict(turn) for turn in self.turns],
            "termination_reason": self.termination_reason,
            "usage": dict(self.usage),
            "policy_publication": self.policy_publication,
            "policy_attestation": self.policy_attestation,
            "calls": list(self.calls),
            "evidence_refs": dict(self.evidence_refs or {}),
            "sampling_plan": _legacy_sampling_plan(self.sampling_plan or {}),
            "sampling_plan_details": dict(self.sampling_plan or {}),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TrainingCapture":
        """Restore and validate one durable native-token episode result."""

        if not isinstance(value, Mapping):
            raise TypeError("training capture must be an object")
        if (
            value.get("schema") != SCHEMA
            or value.get("tokens_native") is not True
            or value.get("trajectory_complete") is not True
        ):
            raise ValueError("unsupported or incomplete native training capture")
        raw_model = value.get("model_identity")
        turns = value.get("turns")
        if not isinstance(turns, list):
            raise TypeError("training capture turns must be a list")
        return cls(
            harness=value.get("harness", ""),
            round_id=value["round_id"],
            task_id=value["task_id"],
            sample_index=value["sample_index"],
            attempt_id=value["attempt_id"],
            policy=PolicyIdentity(**dict(value["policy"])),
            model_identity=(ModelIdentity.from_dict(raw_model) if raw_model is not None else None),
            turns=tuple(TokenTurn(**dict(turn)) for turn in turns),
            termination_reason=value["termination_reason"],
            usage=dict(value["usage"]),
            policy_publication=value.get("policy_publication", ""),
            policy_attestation=value.get("policy_attestation", "declared"),
            calls=tuple(value.get("calls", ())),
            evidence_refs=dict(value.get("evidence_refs", {})),
            sampling_plan=dict(value.get("sampling_plan_details", value.get("sampling_plan", {}))),
        )


@dataclass(frozen=True, slots=True)
class CaptureConfig:
    """Validated per-episode capture settings derived from agent config."""

    plan: SamplingPlan
    task_id: str
    sample_index: int
    model_name: str
    attempt_id: str
    max_calls: int = 16
    require_logprobs: bool = False
    require_policy_attestation: bool = False
    require_model_attestation: bool = True
    finalize_at_budget: bool = False
    logprob_format: str = "native"

    def __post_init__(self) -> None:
        if not isinstance(self.plan, SamplingPlan):
            raise TypeError("plan must be a SamplingPlan")
        _nonempty(self.task_id, "task_id")
        _integer(self.sample_index, 0, "sample_index")
        _nonempty(self.model_name, "model_name")
        _nonempty(self.attempt_id, "attempt_id")
        _integer(self.max_calls, 1, "max_calls")
        if self.max_calls > 1024:
            raise ValueError("max_calls must be no greater than 1024")
        if self.task_id not in self.plan.task_ids:
            raise ValueError("task_id is outside sampling plan")
        if self.sample_index >= self.plan.group_size:
            raise ValueError("sample_index is outside sampling plan")
        if self.plan.model_identity is not None:
            if self.plan.model_identity.model_name != self.model_name:
                raise ValueError("sampling plan model identity differs from harness model")
        if self.logprob_format not in ("native", "token-id-content"):
            raise ValueError("unsupported native capture logprob_format")
        if self.require_logprobs and self.plan.algorithm != "grpo":
            raise ValueError("native logprob capture is only required for GRPO plans")
        if self.require_policy_attestation and not self.plan.policy_publication:
            raise ValueError("policy_publication is required for policy attestation")
        for name in (
            "require_logprobs",
            "require_policy_attestation",
            "require_model_attestation",
            "finalize_at_budget",
        ):
            if type(getattr(self, name)) is not bool:
                raise TypeError(f"{name} must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self.plan)
        value.update(
            {
                "schema": REQUEST_SCHEMA,
                "enabled": True,
                "task_id": self.task_id,
                "sample_index": self.sample_index,
                "model_name": self.model_name,
                "attempt_id": self.attempt_id,
                "max_calls": self.max_calls,
                "finalize_at_budget": self.finalize_at_budget,
                "require_logprobs": self.require_logprobs,
                "require_policy_attestation": self.require_policy_attestation,
                "require_model_attestation": self.require_model_attestation,
            }
        )
        if self.logprob_format != "native":
            value["logprob_format"] = self.logprob_format
        return value


def capture_config_from_dict(
    value: Mapping[str, Any] | None,
    *,
    task_id: str,
    sample_index: int,
    model_name: str,
    attempt_id: str,
) -> CaptureConfig | None:
    """Parse the public ``training`` agent setting for one task/sample."""

    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TypeError("training must be an object")
    unknown = set(value) - _TRAINING_KEYS
    if unknown:
        raise ValueError(f"unsupported training settings: {sorted(unknown)}")
    if "schema" in value and value["schema"] != REQUEST_SCHEMA:
        raise ValueError("unsupported training request schema")
    enabled = value.get("enabled", True)
    if type(enabled) is not bool:
        raise TypeError("enabled must be a boolean")
    if enabled is False:
        return None
    nested = value.get("sampling_plan")
    raw_plan = nested if isinstance(nested, Mapping) else value
    # Top-level values are accepted for concise YAML while nested plans make
    # it explicit which fields Hebe owns.
    plan_values = dict(raw_plan)
    for key in ("model_identity", "policy_publication", "algorithm"):
        if key not in plan_values and key in value:
            plan_values[key] = value[key]
    plan = SamplingPlan.from_dict(plan_values)
    configured_task = value.get("task_id", task_id)
    configured_index = value.get("sample_index", sample_index)
    if (
        type(configured_task) is not str
        or configured_task != task_id
        or type(configured_index) is not int
        or configured_index != sample_index
    ):
        raise ValueError("training task/sample identity differs from runner dispatch")
    model_identity = plan.model_identity
    if model_identity is None:
        raise ValueError("training requires model_identity with tokenizer/template digests")
    if model_identity.model_name != model_name:
        raise ValueError("training model_identity differs from harness model")
    algorithm = plan.algorithm
    require_logs = value.get("require_logprobs", algorithm == "grpo")
    require_attestation = value.get("require_policy_attestation", algorithm == "grpo")
    require_model_attestation = value.get("require_model_attestation", True)
    for name, setting in (
        ("require_logprobs", require_logs),
        ("require_policy_attestation", require_attestation),
        ("require_model_attestation", require_model_attestation),
    ):
        if type(setting) is not bool:
            raise TypeError(f"{name} must be a boolean")
    max_calls = value.get("max_calls", 16)
    return CaptureConfig(
        plan=plan,
        task_id=task_id,
        sample_index=sample_index,
        model_name=model_name,
        attempt_id=attempt_id,
        max_calls=max_calls,
        require_logprobs=require_logs,
        logprob_format=value.get("logprob_format", "native"),
        require_policy_attestation=require_attestation,
        require_model_attestation=require_model_attestation,
        finalize_at_budget=value.get("finalize_at_budget", False),
    )


def validate_training_config(value: object) -> None:
    """Validate syntax that can be checked before a task is dispatched."""

    if value is None:
        return
    if not isinstance(value, Mapping):
        raise TypeError("training must be an object")
    unknown = set(value) - _TRAINING_KEYS
    if unknown:
        raise ValueError(f"unsupported training settings: {sorted(unknown)}")
    if "schema" in value and value["schema"] != REQUEST_SCHEMA:
        raise ValueError("unsupported training request schema")
    enabled = value.get("enabled", True)
    if type(enabled) is not bool:
        raise TypeError("enabled must be a boolean")
    if enabled is False:
        return
    # Task/sample/model values are checked again at solve time against runner
    # identity.  These placeholders only validate the policy/plan structure.
    raw = value.get("sampling_plan")
    plan = dict(raw) if isinstance(raw, Mapping) else dict(value)
    for key in ("model_identity", "policy_publication", "algorithm"):
        if key not in plan and key in value:
            plan[key] = value[key]
    if "policy" not in plan or "model_identity" not in plan:
        raise ValueError("training requires policy and model_identity")
    SamplingPlan.from_dict(plan)
    if value.get("logprob_format", "native") not in ("native", "token-id-content"):
        raise ValueError("unsupported native capture logprob_format")
    max_calls = value.get("max_calls", 16)
    _integer(max_calls, 1, "max_calls")
    if max_calls > 1024:
        raise ValueError("max_calls must be no greater than 1024")
    for key in (
        "require_logprobs",
        "require_policy_attestation",
        "require_model_attestation",
        "finalize_at_budget",
    ):
        if key in value and type(value[key]) is not bool:
            raise TypeError(f"{key} must be a boolean")

# Retain historical trusted pickle and reflection paths through the compatibility alias.
_nonempty.__module__ = 'alphadiana.harness._internal.capture_records'
_integer.__module__ = 'alphadiana.harness._internal.capture_records'
_digest.__module__ = 'alphadiana.harness._internal.capture_records'
_json_bytes.__module__ = 'alphadiana.harness._internal.capture_records'
_legacy_sampling_plan.__module__ = 'alphadiana.harness._internal.capture_records'
_first.__module__ = 'alphadiana.harness._internal.capture_records'
PolicyIdentity.__module__ = 'alphadiana.harness._internal.capture_records'
ModelIdentity.__module__ = 'alphadiana.harness._internal.capture_records'
SamplingPlan.__module__ = 'alphadiana.harness._internal.capture_records'
TokenTurn.__module__ = 'alphadiana.harness._internal.capture_records'
TrainingCapture.__module__ = 'alphadiana.harness._internal.capture_records'
CaptureConfig.__module__ = 'alphadiana.harness._internal.capture_records'
capture_config_from_dict.__module__ = 'alphadiana.harness._internal.capture_records'
validate_training_config.__module__ = 'alphadiana.harness._internal.capture_records'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.capture_records'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'capture_records', _sys.modules[__name__])
