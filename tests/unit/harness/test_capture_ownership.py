"""Capture ownership preserves records without importing transport or policy code."""

import base64
import hashlib
import importlib
import json
import pickle
from pathlib import Path
import subprocess
import sys

import pytest

from alphadiana.harness import capture
from alphadiana.harness.capture import endpoint as capture_endpoint
from alphadiana.harness.capture import records as capture_records
from alphadiana.harness.capture import producer as native_capture
from alphadiana.harness.capture import legacy_batches as training_batches
from tests.unit.harness.test_pi_training import completion, plan, request


@pytest.mark.parametrize(
    "owner,names",
    [
        (
            capture_records,
            "PolicyIdentity ModelIdentity SamplingPlan TokenTurn TrainingCapture CaptureConfig",
        ),
        (native_capture, "NativeCapture"),
        (capture_endpoint, "Backend TokenCaptureEndpoint"),
        (
            training_batches,
            "TrainingSample TrainingBatch TrainingCollectionError NativeTrainingCollector",
        ),
    ],
)
def test_canonical_records_have_direct_pickle_owners(owner, names):
    for name in names.split():
        canonical = getattr(owner, name)
        trusted_global = f"c{owner.__name__}\n{name}\n.".encode()
        assert pickle.loads(trusted_global) is canonical
    assert capture.TrainingCapture is capture_records.TrainingCapture


@pytest.mark.parametrize("order", ["public-first", "records-first"])
def test_record_reader_has_no_transport_batch_or_optional_runtime_import(order):
    code = f"""
import importlib.abc,sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('httpx', 'alphahebe', 'alphaapollo', 'torch'):
            raise AssertionError(fullname)
        if fullname.startswith(('alphadiana.scorer', 'alphadiana.benchmarks')) or fullname in (
            'alphadiana.harness._internal.training',
            'alphadiana.harness.capture.producer',
            'alphadiana.harness.capture.endpoint',
            'alphadiana.harness.capture.legacy_batches',
            'alphadiana.harness.capture.producer',
            'alphadiana.harness.capture.endpoint',
            'alphadiana.harness.capture.legacy_batches',
        ):
            raise AssertionError(fullname)
sys.meta_path.insert(0, Guard())
if {order!r} == 'public-first':
    from alphadiana.harness.capture import TrainingCapture
    from alphadiana.harness.capture.records import TrainingCapture as Owned
else:
    from alphadiana.harness.capture.records import TrainingCapture as Owned
    from alphadiana.harness.capture import TrainingCapture
assert TrainingCapture is Owned
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_actual_native_capture_round_trip_and_batch_are_distinct():
    current = plan()
    producer = native_capture.NativeCapture(current, "task-a", 0, "fixture-v1", 1)
    producer.record(producer.prepare(request()), completion())
    observed = producer.capture()
    assert type(observed) is capture.TrainingCapture
    assert pickle.loads(pickle.dumps(observed)) == observed
    assert observed.turns[0].response_token_ids == (11, 12)
    assert "reward" not in observed.to_dict()
    row = training_batches.TrainingSample(
        current.round_id, "task-a", 0, current.policy, observed.turns, 0.5
    )
    batch = training_batches.TrainingBatch(current, (row,))
    assert batch.to_dict()["schema"] == "alphahebe.training-batch.v2"
    with pytest.raises(ValueError, match="unsupported or incomplete"):
        capture.TrainingCapture.from_dict(batch.to_dict())


def test_historical_json_survives_while_old_python_pickle_requires_old_environment():
    # Trusted repository fixture produced by the exact pre-move implementation.
    fixture = json.loads(
        (Path(__file__).parent / "fixtures/capture_legacy_pickle.json").read_text()
    )
    raw = base64.b64decode(fixture["pickle_base64"], validate=True)
    assert hashlib.sha256(raw).hexdigest() == fixture["pickle_sha256"]
    with pytest.raises(ModuleNotFoundError, match="alphadiana.harness._internal"):
        pickle.loads(raw)
    observed = capture.TrainingCapture.from_dict(fixture["capture"])
    batch = training_batches.TrainingBatch.from_dict(fixture["batch"])
    assert type(observed) is capture.TrainingCapture
    assert type(batch) is training_batches.TrainingBatch
    assert json.loads(json.dumps(observed.to_dict())) == fixture["capture"]
    assert json.loads(json.dumps(batch.diana_dict())) == fixture["batch"]


def test_endpoint_dependency_failure_is_owned_by_transport(monkeypatch):
    # The old module re-exports classes, not mutable module-global overrides.
    # A supported dependency failure is injected at the new actual lookup owner.
    monkeypatch.setattr(capture_endpoint, "httpx", None)
    with pytest.raises(RuntimeError, match="agents.*httpx"):
        capture_endpoint.TokenCaptureEndpoint(capture_endpoint.Backend("http://unused"), object(), 1)


def test_unstarted_capture_endpoint_releases_listener_and_transport():
    endpoint = capture_endpoint.TokenCaptureEndpoint(
        capture_endpoint.Backend("http://unused"), object(), 1
    )
    server = endpoint.server
    endpoint.close()
    endpoint.close()
    assert server.socket.fileno() == -1
    assert endpoint.client.is_closed


def test_existing_native_consumers_select_the_canonical_capture_owner():
    from alphadiana.harness.deepseek_harness.training import DeepSeekCapture

    assert DeepSeekCapture.__bases__ == (native_capture.NativeCapture,)
    assert importlib.import_module(
        "alphadiana.harness.capture.producer"
    ).NativeCapture is (native_capture.NativeCapture)
