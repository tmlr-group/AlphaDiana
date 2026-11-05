"""Legacy scored-group collection and batch projection; scoring remains caller-owned."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import copy
import math
import secrets
from dataclasses import asdict, dataclass, replace
from typing import Any, Callable, Iterable, Mapping

from alphadiana.harness.capture.records import (
    BATCH_SCHEMA,
    PolicyIdentity,
    REQUEST_SCHEMA,
    SamplingPlan,
    TokenTurn,
    TrainingCapture,
    _LEGACY_BATCH_SCHEMA,
    _integer,
    _json_bytes,
    _legacy_sampling_plan,
    _nonempty,
)


@dataclass(frozen=True, slots=True)
class TrainingSample:
    """One complete scored sample; failed episodes are never invented as rows.

    The last fields carry Diana-only provenance so a row can be traced back to
    its native capture.  They are dropped by the Hebe-consumer projection.
    """

    round_id: str
    task_id: str
    sample_index: int
    policy: PolicyIdentity
    turns: tuple[TokenTurn, ...]
    reward: float
    success: bool | None = None
    attempt_id: str = ""
    usage: dict[str, int] | None = None
    termination_reason: str = ""
    policy_attestation: str = ""
    evidence_refs: dict[str, str] | None = None

    def __post_init__(self) -> None:
        _nonempty(self.round_id, "round_id")
        _nonempty(self.task_id, "task_id")
        _integer(self.sample_index, 0, "sample_index")
        if not isinstance(self.policy, PolicyIdentity):
            raise TypeError("policy must be a PolicyIdentity")
        if not isinstance(self.turns, (tuple, list)) or not self.turns:
            raise ValueError("turns must be a nonempty sequence")
        if any(not isinstance(turn, TokenTurn) for turn in self.turns):
            raise TypeError("turns must contain TokenTurn records")
        object.__setattr__(self, "turns", tuple(self.turns))
        if type(self.reward) not in (int, float) or not math.isfinite(self.reward):
            raise ValueError("reward must be a finite number")
        if self.success is not None and type(self.success) is not bool:
            raise ValueError("success must be an explicit boolean or absent")
        if self.attempt_id:
            _nonempty(self.attempt_id, "attempt_id")
        if self.usage is not None:
            if not isinstance(self.usage, Mapping):
                raise TypeError("usage must be an object")
            for key, value in self.usage.items():
                _integer(value, 0, f"usage.{key}")
            object.__setattr__(self, "usage", dict(self.usage))
        if self.termination_reason not in {"", "eos", "token_budget"}:
            raise ValueError("unsupported termination reason")
        if self.policy_attestation not in {"", "declared", "verified"}:
            raise ValueError("unsupported policy attestation state")
        if self.evidence_refs is not None:
            if not isinstance(self.evidence_refs, Mapping) or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in self.evidence_refs.items()
            ):
                raise TypeError("evidence_refs must map names to string references")
            object.__setattr__(self, "evidence_refs", dict(self.evidence_refs))

    @classmethod
    def _hebe_fields(cls, value: Mapping[str, Any]) -> dict[str, Any]:
        """Project one row to the shared schema consumed by Hebe."""

        return {
            key: value[key]
            for key in (
                "round_id",
                "task_id",
                "sample_index",
                "policy",
                "turns",
                "reward",
                "success",
            )
        }


@dataclass(frozen=True, slots=True)
class TrainingBatch:
    """A complete single-policy set of SFT episodes or GRPO groups."""

    plan: SamplingPlan
    samples: tuple[TrainingSample, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.plan, SamplingPlan):
            raise TypeError("plan must be a SamplingPlan")
        if not isinstance(self.samples, (tuple, list)):
            raise TypeError("samples must be a sequence")
        object.__setattr__(self, "samples", tuple(self.samples))
        actual: set[tuple[str, int]] = set()
        for sample in self.samples:
            if not isinstance(sample, TrainingSample):
                raise TypeError("samples must contain TrainingSample records")
            if sample.round_id != self.plan.round_id or sample.policy != self.plan.policy:
                raise ValueError("sample round/policy identity does not match sampling plan")
            identity = (sample.task_id, sample.sample_index)
            if identity in actual:
                raise ValueError("duplicate task/sample identity")
            actual.add(identity)
            if sample.task_id not in self.plan.task_ids:
                raise ValueError("sample task is outside the sampling plan")
            if not 0 <= sample.sample_index < self.plan.group_size:
                raise ValueError("sample index is outside the sampling plan")
            if any(
                len(turn.response_token_ids) > self.plan.max_new_tokens for turn in sample.turns
            ):
                raise ValueError("response exceeds sampling plan's per-call token limit")
        expected = {
            (task_id, index)
            for task_id in self.plan.task_ids
            for index in range(self.plan.group_size)
        }
        if actual != expected:
            raise ValueError("incomplete or unexpected task/sample groups")

    def validate_for(self, algorithm: str) -> None:
        if not isinstance(algorithm, str) or algorithm not in {"sft", "grpo"}:
            raise ValueError("supported training algorithms are sft and grpo")
        if algorithm == "grpo":
            if self.plan.group_size < 2:
                raise ValueError("GRPO requires at least two samples per task")
            if any(
                turn.behavior_log_probs is None for sample in self.samples for turn in sample.turns
            ):
                raise ValueError("GRPO requires native behavior log probabilities")

    def to_dict(self) -> dict[str, Any]:
        """Emit the cross-repository batch consumed by Hebe's ``from_dict``.

        The shared ``SamplingPlan`` is projected to its seven Hebe fields and
        each sample to Hebe's row shape; AlphaDiana's per-sample provenance is
        excluded because Hebe's consumer does not accept extra fields yet.
        """

        return {
            "schema": BATCH_SCHEMA,
            "plan": _legacy_sampling_plan(asdict(self.plan)),
            "samples": [TrainingSample._hebe_fields(asdict(sample)) for sample in self.samples],
        }

    def diana_dict(self) -> dict[str, Any]:
        """Serialize the full-fidelity form kept by AlphaDiana's own archives."""

        return {
            "schema": _LEGACY_BATCH_SCHEMA,
            "plan": asdict(self.plan),
            "samples": [asdict(sample) for sample in self.samples],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TrainingBatch":
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema", "plan", "samples"}
            or value.get("schema")
            not in {BATCH_SCHEMA, "alphahebe.training-batch.v1", _LEGACY_BATCH_SCHEMA}
        ):
            raise ValueError("unsupported training batch schema")
        plan = SamplingPlan.from_dict(value["plan"])
        samples: list[TrainingSample] = []
        for raw in value["samples"]:
            if not isinstance(raw, Mapping):
                raise TypeError("training sample must be an object")
            row = dict(raw)
            row["policy"] = PolicyIdentity(**dict(row["policy"]))
            row["turns"] = tuple(TokenTurn(**dict(turn)) for turn in row["turns"])
            samples.append(TrainingSample(**row))
        return cls(plan, tuple(samples))


class TrainingCollectionError(RuntimeError):
    """No partial group may be handed to a trainer."""


class NativeTrainingCollector:
    """Collect complete SFT/GRPO groups with one fresh agent per sample.

    The collector accepts a Hebe-provided scoring callback but never owns the
    scorer or policy update.  A failure tears down the current agent and
    invalidates the entire group, preserving sample isolation and replayable
    identities.
    """

    def __init__(self, agent_factory: Callable[[], Any]) -> None:
        self.agent_factory = agent_factory

    def collect(
        self,
        tasks: Iterable[Any],
        plan: SamplingPlan,
        base_config: Mapping[str, Any],
        *,
        score: Callable[[Any, Any], Any],
    ) -> TrainingBatch:
        task_list = list(tasks)
        task_map = {task.task_id: task for task in task_list}
        if len(task_map) != len(task_list):
            raise TrainingCollectionError("collector tasks contain duplicate task IDs")
        if set(task_map) != set(plan.task_ids):
            raise TrainingCollectionError("collector tasks do not match sampling plan")
        samples: list[TrainingSample] = []
        for task_id in plan.task_ids:
            task = task_map[task_id]
            for sample_index in range(plan.group_size):
                agent = self.agent_factory()
                config = copy.deepcopy(dict(base_config))
                training_block = copy.deepcopy(dict(base_config.get("training") or {}))
                training_block.pop("sampling_plan", None)
                training_block.update(
                    {
                        **asdict(plan),
                        "schema": REQUEST_SCHEMA,
                        "enabled": True,
                        "task_id": task_id,
                        "sample_index": sample_index,
                        "require_logprobs": plan.algorithm == "grpo",
                        "require_policy_attestation": plan.algorithm == "grpo",
                    }
                )
                config["training"] = training_block
                attempt_id = secrets.token_hex(16)
                config["_execution_id"] = attempt_id
                metadata = dict(getattr(task, "metadata", {}) or {})
                metadata.update({"sample_index": sample_index, "execution_id": attempt_id})
                dispatch = replace(task, metadata=metadata)
                try:
                    agent.setup(config)
                    response = agent.solve(dispatch)
                    response_metadata = getattr(response, "metadata", {}) or {}
                    capture_value = response_metadata.get(
                        "training_capture"
                    ) or response_metadata.get("hebe_training")
                    if not isinstance(capture_value, Mapping):
                        raise TrainingCollectionError(
                            "Native harness response omitted training capture"
                        )
                    capture = _capture_from_dict(capture_value)
                    if capture.harness and capture.harness != getattr(agent, "name", None):
                        raise TrainingCollectionError(
                            "Capture harness differs from executing agent"
                        )
                    if (
                        capture.round_id != plan.round_id
                        or capture.task_id != task_id
                        or capture.sample_index != sample_index
                        or capture.policy != plan.policy
                        or capture.model_identity != plan.model_identity
                    ):
                        raise TrainingCollectionError(
                            "Native capture identity differs from sampling plan"
                        )
                    if capture_value.get("trajectory_complete") is not True:
                        raise TrainingCollectionError(
                            "Native harness response contains an incomplete training capture"
                        )
                    expected_sampling = _legacy_sampling_plan(asdict(plan))
                    if _json_bytes(capture_value.get("sampling_plan")) != _json_bytes(
                        expected_sampling
                    ):
                        raise TrainingCollectionError(
                            "Native capture sampling settings differ from plan"
                        )
                    if plan.algorithm == "grpo":
                        if capture.policy_attestation != "verified":
                            raise TrainingCollectionError(
                                "GRPO capture lacks verified policy attestation"
                            )
                        if capture.policy_publication != plan.policy_publication:
                            raise TrainingCollectionError(
                                "GRPO capture policy publication differs from plan"
                            )
                    score_result = score(task, response)
                    reward = _score_value(score_result)
                    samples.append(
                        TrainingSample(
                            plan.round_id,
                            task_id,
                            sample_index,
                            plan.policy,
                            capture.turns,
                            reward,
                            _success_value(score_result),
                            attempt_id=capture.attempt_id,
                            usage=dict(capture.usage),
                            termination_reason=capture.termination_reason,
                            policy_attestation=capture.policy_attestation,
                            evidence_refs=dict(capture.evidence_refs or {}),
                        )
                    )
                except TrainingCollectionError:
                    raise
                except Exception as exc:
                    raise TrainingCollectionError(
                        f"training sample {task_id}/{sample_index} failed"
                    ) from exc
                finally:
                    try:
                        agent.teardown()
                    except Exception:
                        pass
        batch = TrainingBatch(plan, tuple(samples))
        batch.validate_for(plan.algorithm)
        return batch


def _score_value(value: Any) -> float:
    if isinstance(value, Mapping):
        value = value.get("score", value.get("reward"))
    elif hasattr(value, "score"):
        value = value.score
    if type(value) not in (int, float) or not math.isfinite(value):
        raise TrainingCollectionError("score callback returned a non-finite reward")
    return float(value)


def _success_value(value: Any) -> bool | None:
    if isinstance(value, Mapping):
        result = value.get("correct")
        return result if type(result) is bool else None
    if hasattr(value, "correct"):
        result = value.correct
        return result if type(result) is bool else None
    return None


def _capture_from_dict(value: Mapping[str, Any]) -> TrainingCapture:
    try:
        return TrainingCapture.from_dict(value)
    except (KeyError, TypeError, ValueError) as exc:
        raise TrainingCollectionError(str(exc)) from exc

# Retain historical trusted pickle and reflection paths through the compatibility alias.
TrainingSample.__module__ = 'alphadiana.harness._internal.training_batches'
TrainingBatch.__module__ = 'alphadiana.harness._internal.training_batches'
TrainingCollectionError.__module__ = 'alphadiana.harness._internal.training_batches'
NativeTrainingCollector.__module__ = 'alphadiana.harness._internal.training_batches'
_score_value.__module__ = 'alphadiana.harness._internal.training_batches'
_success_value.__module__ = 'alphadiana.harness._internal.training_batches'
_capture_from_dict.__module__ = 'alphadiana.harness._internal.training_batches'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.training_batches'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'training_batches', _sys.modules[__name__])
