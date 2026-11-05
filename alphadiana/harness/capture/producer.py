"""Native token attribution and complete-episode capture from observed serving responses."""

from __future__ import annotations

import sys as _sys
from importlib import import_module as _import_module

import copy
import hashlib
import json
import math
from dataclasses import asdict
from typing import Any, Mapping

from alphadiana.harness.capture.records import (
    MAX_CAPTURE_BYTES,
    ModelIdentity,
    SamplingPlan,
    TokenTurn,
    TrainingCapture,
    _SHA256,
    _integer,
    _json_bytes,
    _nonempty,
)


def _tool_identity(tools: Any) -> tuple[tuple[str, str, Any], ...]:
    """Canonicalize tool calls while ignoring JSON argument whitespace."""

    if not isinstance(tools, list) or not tools:
        raise ValueError("missing generated tool calls")
    identities = []
    for tool in tools:
        if not isinstance(tool, Mapping) or tool.get("type") != "function":
            raise ValueError("unsupported tool type")
        function = tool.get("function")
        if not isinstance(function, Mapping):
            raise ValueError("malformed function tool call")
        try:
            arguments = json.loads(function["arguments"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("tool arguments are not valid JSON") from exc
        identities.append((str(tool.get("id", "")), str(function.get("name", "")), arguments))
    if any(not identity[0] or not identity[1] for identity in identities):
        raise ValueError("tool call identity is incomplete")
    if len({identity[0] for identity in identities}) != len(identities):
        raise ValueError("duplicate tool call identity")
    return tuple(identities)


def _identity_from_response(response: Mapping[str, Any]) -> Mapping[str, Any] | None:
    for key in ("model_identity", "serving_identity", "model_metadata"):
        candidate = response.get(key)
        if isinstance(candidate, Mapping):
            return candidate
    return None


def _weights_digest_from_response(response: Mapping[str, Any]) -> str:
    for key in ("policy_identity", "serving_policy", "policy"):
        candidate = response.get(key)
        if isinstance(candidate, Mapping):
            digest = candidate.get("weights_digest")
            if isinstance(digest, str) and _SHA256.fullmatch(digest):
                return digest
    return ""


class NativeCapture:
    """Validate and retain native completion records for one native episode."""

    def __init__(
        self,
        plan: SamplingPlan,
        task_id: str,
        sample_index: int,
        model_name: str,
        max_calls: int,
        *,
        require_logprobs: bool = False,
        logprob_format: str = "native",
        attempt_id: str = "capture",
        model_identity: ModelIdentity | None = None,
        require_policy_attestation: bool = False,
        require_model_attestation: bool | None = None,
        finalize_at_budget: bool = False,
    ) -> None:
        if not isinstance(plan, SamplingPlan):
            raise TypeError("plan must be a SamplingPlan")
        _integer(sample_index, 0, "sample_index")
        _nonempty(task_id, "task_id")
        _nonempty(model_name, "model_name")
        _nonempty(attempt_id, "attempt_id")
        _integer(max_calls, 1, "max_calls")
        if max_calls > 1024:
            raise ValueError("max_calls must be no greater than 1024")
        if task_id not in plan.task_ids:
            raise ValueError("task_id is outside sampling plan")
        if sample_index >= plan.group_size:
            raise ValueError("sample_index is outside sampling plan")
        if model_identity is None:
            model_identity = plan.model_identity
        if model_identity is not None and not isinstance(model_identity, ModelIdentity):
            raise TypeError("model_identity must be a ModelIdentity")
        if plan.model_identity is not None and model_identity != plan.model_identity:
            raise ValueError("serving model identity differs from sampling plan")
        if model_identity is not None and model_identity.model_name != model_name:
            raise ValueError("model identity differs from harness model")
        if require_model_attestation is None:
            require_model_attestation = model_identity is not None
        for name, value in (
            ("require_logprobs", require_logprobs),
            ("require_policy_attestation", require_policy_attestation),
            ("require_model_attestation", require_model_attestation),
            ("finalize_at_budget", finalize_at_budget),
        ):
            if type(value) is not bool:
                raise TypeError(f"{name} must be a boolean")
        self.plan = plan
        self.model_name = model_name
        self.model_identity = model_identity
        self.task_id = task_id
        self.sample_index = sample_index
        self.attempt_id = attempt_id
        self.max_calls = max_calls
        self.finalize_at_budget = finalize_at_budget
        self.require_logprobs = bool(require_logprobs)
        if logprob_format not in ("native", "token-id-content"):
            raise ValueError("unsupported native capture logprob_format")
        self.logprob_format = logprob_format
        self.require_policy_attestation = bool(require_policy_attestation)
        self.require_model_attestation = bool(require_model_attestation)
        if self.require_policy_attestation and not plan.policy_publication:
            raise ValueError("policy_publication is required for policy attestation")
        self.identity = [plan.seed, plan.round_id, task_id, sample_index]
        self.calls: list[dict[str, Any]] = []
        self.turns: list[TokenTurn] = []
        self._captured_bytes = 0
        self.failed = False
        self._attested_calls = 0

    def _ensure_live(self) -> None:
        if self.failed or len(self.calls) >= self.max_calls:
            raise ValueError("native capture failed or exhausted its model-call budget")

    def prepare(self, request: Mapping[str, Any]) -> dict[str, Any]:
        self._ensure_live()
        if not isinstance(request, Mapping):
            raise ValueError("provider request must be an object")
        if request.get("model") != self.model_name:
            raise ValueError("harness requested a different model")
        messages = request.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ValueError("expected nonempty chat messages")
        if any(not isinstance(message, Mapping) for message in messages):
            raise ValueError("chat messages must be objects")
        if request.get("parallel_tool_calls") is False:
            # Filtering after generation would leave native IDs for actions that
            # were not executed, so such trajectories cannot train safely.
            raise ValueError("post-generation tool-call filtering is not trainable")
        if self.calls:
            previous = self.calls[-1]
            before = previous["request"]["messages"]
            choice = previous["response"]["choices"][0]
            tools = choice["message"].get("tool_calls") or []
            if choice["finish_reason"] != "tool_calls" or not tools:
                raise ValueError("unexpected model call after terminal answer")
            if messages[: len(before)] != before:
                raise ValueError("context reset/compaction is not supported by native capture")
            following = messages[len(before) :]
            if not following or following[0].get("role") != "assistant":
                raise ValueError("missing previous assistant tool call")
            if _tool_identity(following[0].get("tool_calls")) != _tool_identity(tools):
                raise ValueError("harness changed the generated tool calls")
            results = following[1:]
            if len(results) != len(tools) or any(row.get("role") != "tool" for row in results):
                raise ValueError("missing or unexpected tool observations")
            if sorted(row.get("tool_call_id", "") for row in results) != sorted(
                row["id"] for row in tools
            ):
                raise ValueError("tool result identity does not match the generated call")

        allowed = {
            "model",
            "messages",
            "tools",
            "tool_choice",
            "parallel_tool_calls",
            "stream",
            "stream_options",
            # Pi 0.85 sends ``store: false`` on every OpenAI-compatible
            # request.  It is provider bookkeeping rather than capture state;
            # accept it at the boundary and deliberately omit it from the
            # upstream payload below.
            "store",
            "n",
            "max_tokens",
            "max_completion_tokens",
            "temperature",
            "top_p",
            "presence_penalty",
            "frequency_penalty",
            "logprobs",
            "top_logprobs",
            "top_k",
            "min_p",
            "repetition_penalty",
            "chat_template_kwargs",
            "return_token_ids",
            "return_tokens_as_token_ids",
            "user",
        }
        unsupported = set(request) - allowed
        if unsupported:
            raise ValueError(f"unsupported provider request fields: {sorted(unsupported)}")
        for key in ("reasoning_effort", "response_format", "stop"):
            if key in request:
                raise ValueError(
                    f"{key} is not supported by native training capture and would be "
                    "silently dropped"
                )
        if "return_tokens_as_token_ids" in request and (
            type(request["return_tokens_as_token_ids"]) is not bool
            or request["return_tokens_as_token_ids"] != (self.logprob_format == "token-id-content")
        ):
            raise ValueError("token-ID logprob request differs from configured logprob_format")
        requested_template = request.get("chat_template_kwargs")
        if requested_template is not None and dict(requested_template) != dict(
            self.plan.chat_template_kwargs
        ):
            raise ValueError("chat_template_kwargs override differs from the sampling plan")
        payload = {
            key: copy.deepcopy(request[key])
            for key in (
                "model",
                "messages",
                "tools",
                "tool_choice",
                "parallel_tool_calls",
            )
            if key in request
        }
        seed = int.from_bytes(
            hashlib.sha256(_json_bytes([*self.identity, len(self.calls)])).digest()[:4],
            "big",
        )
        payload.update(
            stream=False,
            n=1,
            return_token_ids=True,
            logprobs=True,
            top_logprobs=0,
            max_tokens=self.plan.max_new_tokens,
            temperature=self.plan.temperature,
            top_p=1.0,
            top_k=-1,
            min_p=0.0,
            repetition_penalty=1.0,
            presence_penalty=0.0,
            frequency_penalty=0.0,
            seed=seed,
            chat_template_kwargs=dict(self.plan.chat_template_kwargs),
        )
        if self.logprob_format == "token-id-content":
            # vLLM can label each native logprob entry with its exact token ID.
            # Decoded token text alone cannot prove alignment and is never retokenized.
            payload["return_tokens_as_token_ids"] = True
        if (
            self.finalize_at_budget
            and len(self.calls) == self.max_calls - 1
            and payload.get("tools")
        ):
            # Reserve the last permitted real completion for a final answer.
            # Messages and tool declarations remain intact; native evidence
            # records this actual provider request, not a fabricated response.
            payload["tool_choice"] = "none"
        return payload

    def _check_model_identity(self, response: Mapping[str, Any]) -> None:
        expected = self.model_identity
        if expected is None:
            return
        echoed = _identity_from_response(response)
        if echoed is None:
            if self.require_model_attestation:
                raise ValueError(
                    "training capture requires a serving model/tokenizer/chat-template identity"
                )
            return
        actual = ModelIdentity.from_dict(echoed)
        if actual != expected:
            raise ValueError("serving model/tokenizer/chat-template identity mismatch")

    def _check_policy_attestation(
        self, response: Mapping[str, Any], choice: Mapping[str, Any]
    ) -> None:
        expected = self.plan.policy_publication
        candidates = (
            response.get("policy_publication"),
            response.get("policy_attestation"),
            choice.get("policy_publication"),
            choice.get("policy_attestation"),
        )
        actual = ""
        for value in candidates:
            if isinstance(value, Mapping):
                value = value.get(
                    "policy_publication",
                    value.get("publication", value.get("version", "")),
                )
            if value not in (None, ""):
                actual = str(value)
                break
        expected_weights = self.plan.policy.weights_digest
        reported_weights = _weights_digest_from_response(response)
        attested = actual == expected and bool(actual) and reported_weights == expected_weights
        server_reported = bool(actual) or bool(reported_weights)
        if server_reported and not attested:
            raise ValueError(
                "native capture rejected a serving policy publication or weights "
                "digest that differs from the sampling plan"
            )
        if self.require_policy_attestation and not attested:
            raise ValueError(
                "on-policy capture requires a serving policy publication and "
                "weights digest matching the sampling plan"
            )
        if attested:
            self._attested_calls += 1

    def record(self, request: Mapping[str, Any], response: Mapping[str, Any]) -> None:
        if self.failed:
            raise ValueError("native capture is poisoned")
        if not isinstance(response, Mapping):
            raise ValueError("completion response must be an object")
        choices = response.get("choices", [])
        if (
            response.get("model") != self.model_name
            or not isinstance(choices, list)
            or len(choices) != 1
        ):
            raise ValueError("completion model/cardinality mismatch")
        choice = choices[0]
        if not isinstance(choice, Mapping) or choice.get("index") != 0:
            raise ValueError("completion choice index mismatch")
        finish_reason = choice.get("finish_reason")
        if finish_reason not in {"stop", "tool_calls", "length"}:
            raise ValueError("partial or unsupported completion")
        message = choice.get("message", {})
        if not isinstance(message, Mapping) or message.get("role") != "assistant":
            raise ValueError("completion is not an assistant message")
        tools = message.get("tool_calls") or []
        if self.finalize_at_budget and len(self.calls) == self.max_calls - 1 and tools:
            raise ValueError("final budget completion must not contain tool calls")
        if finish_reason == "tool_calls":
            _tool_identity(tools)
        elif tools:
            raise ValueError("tool calls require a tool_calls finish reason")
        if (
            finish_reason != "tool_calls"
            and not message.get("content")
            and finish_reason != "length"
        ):
            raise ValueError("empty final answer")
        prompt = response.get("prompt_token_ids")
        tokens = choice.get("token_ids")
        if not isinstance(prompt, list) or not prompt:
            raise ValueError("provider omitted native prompt token IDs")
        if not isinstance(tokens, list) or not tokens:
            raise ValueError("provider omitted native response token IDs")
        for name, values in (
            ("prompt_token_ids", prompt),
            ("response_token_ids", tokens),
        ):
            for token in values:
                _integer(token, 0, name)
        usage = response.get("usage")
        if not isinstance(usage, Mapping):
            raise ValueError("provider omitted native token usage")
        expected_usage = {
            "prompt_tokens": len(prompt),
            "completion_tokens": len(tokens),
        }
        for key, expected_value in expected_usage.items():
            if usage.get(key) != expected_value:
                raise ValueError("native token count differs from provider usage")
        if usage.get("total_tokens", len(prompt) + len(tokens)) != len(prompt) + len(tokens):
            raise ValueError("native token count differs from provider usage")
        if len(tokens) > self.plan.max_new_tokens:
            raise ValueError("provider exceeded per-call token budget")
        if finish_reason == "length" and len(tokens) != self.plan.max_new_tokens:
            raise ValueError("length completion did not consume the sampling budget")
        logprobs = choice.get("native_log_probs")
        if logprobs is None:
            # A few serving implementations use a top-level extension for this
            # field; accept it only when it is explicitly aligned to this choice.
            logprobs = response.get("native_log_probs")
        if self.logprob_format == "token-id-content":
            labelled = choice.get("logprobs")
            content = labelled.get("content") if isinstance(labelled, Mapping) else None
            if not isinstance(content, list) or len(content) != len(tokens):
                raise ValueError("token-ID logprobs must cover every native response token")
            observed = []
            for token, entry in zip(tokens, content):
                if not isinstance(entry, Mapping) or entry.get("token") != f"token_id:{token}":
                    raise ValueError("token-ID logprob alignment differs from native response IDs")
                value = entry.get("logprob")
                # vLLM's -9999 sentinel/clamping floor is not an exact observed value.
                if type(value) not in (int, float) or not math.isfinite(value) or not -9999 < value <= 0:
                    raise ValueError("token-ID logprob is missing, nonfinite, positive or clamped")
                observed.append(value)
            for extension in (choice.get("native_log_probs"), response.get("native_log_probs")):
                if extension is not None and extension != observed:
                    raise ValueError("native and token-ID logprob fields disagree")
            logprobs = observed
        if self.require_logprobs and logprobs is None:
            raise ValueError("on-policy capture requires native behavior log probabilities")
        turn = TokenTurn(
            tuple(prompt),
            tuple(tokens),
            (1,) * len(tokens),
            tuple(logprobs) if logprobs is not None else None,
        )
        self._check_model_identity(response)
        self._check_policy_attestation(response, choice)
        call = {
            "call_index": len(self.calls),
            "request_id": f"{self.attempt_id}:{len(self.calls)}",
            "request": copy.deepcopy(dict(request)),
            "response": copy.deepcopy(dict(response)),
        }
        call_bytes = len(_json_bytes(call))
        if self._captured_bytes + call_bytes > MAX_CAPTURE_BYTES:
            raise ValueError("native capture evidence exceeds its byte bound")
        self._captured_bytes += call_bytes
        self.turns.append(turn)
        self.calls.append(call)

    def finish(self) -> tuple[TokenTurn, ...]:
        if self.failed or not self.calls:
            raise ValueError("no complete native-token trajectory")
        last = self.calls[-1]["response"]["choices"][0]
        finish_reason = last.get("finish_reason")
        if finish_reason not in {"stop", "length"}:
            raise ValueError("no complete native-token trajectory")
        return tuple(self.turns)

    def capture(self) -> TrainingCapture:
        self.finish()
        last = self.calls[-1]["response"]["choices"][0]
        termination_reason = "eos" if last["finish_reason"] == "stop" else "token_budget"
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        for call in self.calls:
            values = call["response"]["usage"]
            usage["prompt_tokens"] += int(values["prompt_tokens"])
            usage["completion_tokens"] += int(values["completion_tokens"])
            usage["total_tokens"] += int(
                values.get(
                    "total_tokens",
                    int(values["prompt_tokens"]) + int(values["completion_tokens"]),
                )
            )
        return TrainingCapture(
            round_id=self.plan.round_id,
            task_id=self.task_id,
            sample_index=self.sample_index,
            attempt_id=self.attempt_id,
            policy=self.plan.policy,
            model_identity=self.model_identity,
            turns=tuple(self.turns),
            termination_reason=termination_reason,
            usage=usage,
            policy_publication=self.plan.policy_publication,
            policy_attestation=(
                "verified" if self._attested_calls == len(self.calls) else "declared"
            ),
            calls=tuple(self.calls),
            evidence_refs={
                "result_metadata": "metadata.training_capture",
                "response_json": "response_json.native_training_capture",
            },
            sampling_plan=asdict(self.plan),
        )

# Retain historical trusted pickle and reflection paths through the compatibility alias.
_tool_identity.__module__ = 'alphadiana.harness._internal.native_capture'
_identity_from_response.__module__ = 'alphadiana.harness._internal.native_capture'
_weights_digest_from_response.__module__ = 'alphadiana.harness._internal.native_capture'
NativeCapture.__module__ = 'alphadiana.harness._internal.native_capture'

# The historical module must exist even when its canonical owner is imported first.
# This preserves cold inspect/type-hint lookup as well as trusted pickle globals.
_sys.modules['alphadiana.harness._internal.native_capture'] = _sys.modules[__name__]
setattr(_import_module('alphadiana.harness._internal'), 'native_capture', _sys.modules[__name__])
