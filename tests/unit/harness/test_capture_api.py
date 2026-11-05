"""Public native capture handoff preserves actual producer and refusal contracts."""

import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from alphadiana.harness import capture
from alphadiana.harness._internal.training import NativeCapture
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.deepseek_harness.training import DeepSeekCapture
from tests.unit.harness.test_deepseek_training import wire_request
from tests.unit.harness.test_pi_training import completion, plan, request


def test_version_gate_is_cold_and_record_has_no_optional_consumer_imports():
    code = """
import importlib.abc
import sys

class Forbid(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'alphaapollo', 'alphahebe', 'torch', 'transformers'}:
            raise AssertionError('optional consumer imported: ' + fullname)
        if fullname.startswith(('alphadiana.scorer', 'alphadiana.benchmarks')):
            raise AssertionError('scoring imported: ' + fullname)

sys.meta_path.insert(0, Forbid())
from alphadiana.harness import capture
assert capture.NATIVE_CAPTURE_API_VERSION == 1
assert 'alphadiana.harness._internal.training' not in sys.modules
assert 'httpx' not in sys.modules
from alphadiana.harness.capture import TrainingCapture
from alphadiana.harness._internal.training import TrainingCapture as Canonical
assert TrainingCapture is Canonical
assert capture.__all__ == ['NATIVE_CAPTURE_API_VERSION', 'TrainingCapture']
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _native_response(harness="pi"):
    current = plan(algorithm="grpo", group_size=2)
    producer = (NativeCapture if harness == "pi" else DeepSeekCapture)(
        current,
        "task-a",
        0,
        "fixture-v1",
        2,
        attempt_id="attempt-1",
        require_logprobs=True,
        require_policy_attestation=True,
    )
    prepared = producer.prepare(request() if harness == "pi" else wire_request())
    producer.record(prepared, completion())
    full = producer.capture().to_dict()
    full["harness"] = harness
    projected = copy.deepcopy(full)
    projected.pop("calls")  # Existing native producer's protected-call projection.
    return AgentResponse(
        answer="answer", metadata={"training_capture": full, "hebe_training": projected}
    )


@pytest.mark.parametrize("harness", ["pi", "deepseek_harness"])
def test_actual_native_producer_round_trip_keeps_projected_evidence(harness):
    response = _native_response(harness)
    wire = json.loads(json.dumps(response.metadata["hebe_training"]))
    original = copy.deepcopy(wire)
    restored = capture.TrainingCapture.from_dict(wire)
    assert restored.harness == harness
    assert restored.attempt_id == "attempt-1"
    assert restored.policy_attestation == "verified"
    assert restored.turns[0].response_token_ids == (11, 12)
    assert restored.turns[0].behavior_log_probs == (-0.1, -0.2)
    assert restored.calls == ()
    assert response.metadata["training_capture"]["calls"]
    assert wire == original
    assert json.loads(json.dumps(restored.to_dict())) == {**original, "calls": []}
    assert capture.TrainingCapture.from_dict(restored.to_dict()) == restored
    assert "score" not in restored.to_dict()
    assert "reward" not in restored.to_dict()


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("schema", "alphahebe.training-batch.v2", "unsupported or incomplete"),
        ("tokens_native", False, "unsupported or incomplete"),
        ("trajectory_complete", False, "unsupported or incomplete"),
        ("harness", "hebe_opencode", "Unsupported capture harness"),
        ("attempt_id", "", "attempt_id"),
        ("policy_attestation", "trusted-by-parser", "attestation"),
        ("sample_index", True, "sample_index"),
    ],
)
def test_incompatible_or_incomplete_native_capture_is_rejected(field, value, message):
    wire = _native_response().metadata["hebe_training"]
    wire[field] = value
    with pytest.raises(ValueError, match=message):
        capture.TrainingCapture.from_dict(wire)


@pytest.mark.parametrize("failure", ["usage", "logprobs", "mask", "policy"])
def test_native_token_and_identity_validation_survives_public_reader(failure):
    wire = _native_response().metadata["hebe_training"]
    if failure == "usage":
        wire["usage"]["completion_tokens"] += 1
    elif failure == "logprobs":
        wire["turns"][0]["behavior_log_probs"] = [0.5, -0.2]
    elif failure == "mask":
        wire["turns"][0]["response_mask"] = [1]
    else:
        wire["policy"]["weights_digest"] = "unverified-name"
    with pytest.raises(ValueError):
        capture.TrainingCapture.from_dict(wire)


def test_historical_record_remains_readable_without_claiming_authentication():
    path = (
        Path(__file__).parents[3]
        / "docs/harnesses/examples/pi-training-episode-result.json"
    )
    wire = json.loads(path.read_text())
    wire["policy_attestation"] = "declared"
    restored = capture.TrainingCapture.from_dict(wire)
    assert restored.harness == ""  # Existing historical record predates this field.
    assert restored.policy_attestation == "declared"
    assert restored.termination_reason == "eos"
    assert restored.to_dict()["schema"] == "alphadiana.native-training.v1"


def test_port_does_not_export_collector_or_training_policy():
    for name in (
        "NativeTrainingCollector",
        "TrainingBatch",
        "SamplingPlan",
        "TokenCaptureEndpoint",
    ):
        with pytest.raises(AttributeError):
            getattr(capture, name)
