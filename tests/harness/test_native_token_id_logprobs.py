"""Constructed wire fixtures; no model or serving identity is qualified here."""

import copy
from dataclasses import asdict
import pytest
from alphadiana.harness._internal.capture_records import (
    ModelIdentity,
    PolicyIdentity,
    SamplingPlan,
    capture_config_from_dict,
    validate_training_config,
)
from alphadiana.harness._internal.native_capture import NativeCapture


@pytest.fixture
def plan():
    return SamplingPlan(
        "round",
        PolicyIdentity("a" * 64, "b" * 64, "c" * 64),
        ("task",),
        1,
        8,
        1.0,
        0,
        ModelIdentity("fixture", "revision", "b" * 64, "c" * 64),
    )


def request():
    return {"model": "fixture", "messages": [{"role": "user", "content": "fixture"}]}


def response(plan):
    return {
        "model": "fixture",
        "id": "constructed-only",
        "model_identity": asdict(plan.model_identity),
        "prompt_token_ids": [10, 20],
        "usage": {"prompt_tokens": 2, "completion_tokens": 2, "total_tokens": 4},
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "token_ids": [30, 40],
                "message": {"role": "assistant", "content": "answer"},
                "logprobs": {
                    "content": [
                        {"token": "token_id:30", "logprob": -0.25},
                        {"token": "token_id:40", "logprob": -1.5},
                    ]
                },
            }
        ],
    }


def capture(plan):
    return NativeCapture(
        plan, "task", 0, "fixture", 1, logprob_format="token-id-content"
    )


def test_observed_ids_and_values_preserved_without_response_rewrite(plan):
    producer = capture(plan)
    prepared = producer.prepare(request())
    assert (
        prepared["return_tokens_as_token_ids"] is prepared["return_token_ids"] is True
    )
    original = response(plan)
    before = copy.deepcopy(original)
    producer.record(prepared, original)
    result = producer.capture()
    assert result.turns[0].response_token_ids == (30, 40)
    assert result.turns[0].behavior_log_probs == (-0.25, -1.5)
    assert original == before == result.calls[0]["response"]
    assert "native_log_probs" not in original["choices"][0]
    assert result.policy_attestation == "declared"


def test_default_native_mode_preserves_request_and_values(plan):
    producer = NativeCapture(plan, "task", 0, "fixture", 1)
    prepared = producer.prepare(request())
    assert "return_tokens_as_token_ids" not in prepared
    original = response(plan)
    original["choices"][0]["native_log_probs"] = [-0.2, -0.3]
    producer.record(prepared, original)
    assert producer.capture().turns[0].behavior_log_probs == (-0.2, -0.3)


@pytest.mark.parametrize(
    "mutation",
    [
        "decoded-text",
        "different-id",
        "missing-entry",
        "extra-entry",
        "missing-logprob",
        "sentinel",
        "clamped",
        "nan",
        "infinity",
        "positive",
        "boolean",
        "conflicting-native",
    ],
)
def test_unproven_values_refused_without_partial_record(plan, mutation):
    producer = capture(plan)
    original = response(plan)
    entries = original["choices"][0]["logprobs"]["content"]
    if mutation == "decoded-text":
        entries[0]["token"] = "answer"
    elif mutation == "different-id":
        entries[0]["token"] = "token_id:31"
    elif mutation == "missing-entry":
        entries.pop()
    elif mutation == "extra-entry":
        entries.append(entries[0])
    elif mutation == "missing-logprob":
        entries[0].pop("logprob")
    elif mutation == "conflicting-native":
        original["choices"][0]["native_log_probs"] = [-1.0, -1.0]
    else:
        entries[0]["logprob"] = {
            "sentinel": -9999,
            "clamped": -10000,
            "nan": float("nan"),
            "infinity": float("-inf"),
            "positive": 0.1,
            "boolean": True,
        }[mutation]
    with pytest.raises(ValueError, match="logprob"):
        producer.record(producer.prepare(request()), original)
    assert producer.calls == producer.turns == []


def test_wire_format_does_not_substitute_attestation(plan):
    producer = capture(plan)
    original = response(plan)
    original.pop("model_identity")
    with pytest.raises(ValueError, match="model/tokenizer/chat-template"):
        producer.record(producer.prepare(request()), original)
    assert producer.calls == []


@pytest.mark.parametrize("value", [False, 1, "true"])
def test_request_cannot_override_format(plan, value):
    with pytest.raises(ValueError, match="configured logprob_format"):
        capture(plan).prepare({**request(), "return_tokens_as_token_ids": value})


def test_explicit_config_reaches_capture(plan):
    config = {**asdict(plan), "logprob_format": "token-id-content"}
    validate_training_config(config)
    parsed = capture_config_from_dict(
        config,
        task_id="task",
        sample_index=0,
        model_name="fixture",
        attempt_id="attempt",
    )
    assert (
        parsed.logprob_format
        == parsed.to_dict()["logprob_format"]
        == "token-id-content"
    )
    assert parsed.require_model_attestation is True and parsed.require_logprobs is False


@pytest.mark.parametrize("value", ["unknown", None, True, []])
def test_bad_format_refuses_before_runtime(plan, value):
    config = {**asdict(plan), "logprob_format": value}
    with pytest.raises(ValueError, match="logprob_format"):
        validate_training_config(config)
    with pytest.raises(ValueError, match="logprob_format"):
        capture_config_from_dict(
            config,
            task_id="task",
            sample_index=0,
            model_name="fixture",
            attempt_id="attempt",
        )
    with pytest.raises(ValueError, match="logprob_format"):
        NativeCapture(plan, "task", 0, "fixture", 1, logprob_format=value)


def test_endpoint_forwards_explicit_wire_mode_and_keeps_original_response(plan):
    import json
    from urllib.request import Request, urlopen
    from alphadiana.harness._internal.capture_endpoint import (
        Backend,
        TokenCaptureEndpoint,
    )

    producer = capture(plan)
    observed = []
    original = response(plan)

    def complete(payload):
        observed.append(copy.deepcopy(payload))
        return original

    with TokenCaptureEndpoint(
        Backend("http://unused-fixture"), producer, 3, complete=complete
    ) as endpoint:
        outgoing = Request(
            endpoint.base_url + "/chat/completions",
            data=json.dumps({**request(), "stream": True}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + endpoint.key,
            },
        )
        with urlopen(outgoing, timeout=3) as result:
            assert b"data: [DONE]" in result.read()
    assert len(observed) == 1 and observed[0]["return_tokens_as_token_ids"] is True
    assert producer.capture().turns[0].behavior_log_probs == (-0.25, -1.5)
    assert producer.capture().calls[0]["response"] == original


def test_native_extensions_cannot_disagree_with_each_other(plan):
    producer = capture(plan)
    original = response(plan)
    original["choices"][0]["native_log_probs"] = [-0.25, -1.5]
    original["native_log_probs"] = [-1.0, -1.0]
    with pytest.raises(ValueError, match="disagree"):
        producer.record(producer.prepare(request()), original)


def test_default_config_serialization_remains_unchanged(plan):
    parsed = capture_config_from_dict(
        asdict(plan),
        task_id="task",
        sample_index=0,
        model_name="fixture",
        attempt_id="attempt",
    )
    assert parsed.logprob_format == "native"
    assert "logprob_format" not in parsed.to_dict()
