"""Recovery never reruns a model or accepts another/unfinished container."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from alphadiana.harness._native.invocation import decode_native_response, read_native_log


def log(tmp_path, value=None):
    path = tmp_path / "native.log"
    value = (
        json.dumps({"answer": "real final", "finish_reason": "stop"})
        if value is None
        else value
    )
    path.write_text("timestamp stdout F " + value + "\n")
    return path


def state():
    return {
        "Name": "owned",
        "Config": {"Labels": {"alphadiana.execution": "execution"}},
        "State": {"Status": "exited", "ExitCode": 0},
        "RestartCount": 0,
    }


class Runtime:
    def __init__(self, inspection=None):
        self.inspection = state() if inspection is None else inspection
        self.calls = []

    def inspect(self, name, **kwargs):
        self.calls.append("inspect")
        return SimpleNamespace(stdout=json.dumps([self.inspection]))


def test_complete_attach_needs_no_fallback():
    runtime = Runtime()
    original = {"answer": "x", "finish_reason": "stop"}
    assert (
        decode_native_response(
            SimpleNamespace(stdout=json.dumps(original)), runtime, "owned", "execution"
        )
        == original
    )
    assert runtime.calls == []


def test_lost_attach_is_recovered_from_owned_complete_log(tmp_path):
    runtime = Runtime()
    result = decode_native_response(
        SimpleNamespace(stdout='{"answer":'),
        runtime,
        "owned",
        "execution",
        log(tmp_path),
    )
    assert result["answer"] == "real final"
    assert result["response_json"]["transport_delivery"]["resampled"] is False
    assert runtime.calls == ["inspect"]


@pytest.mark.parametrize(
    "patch", ["wrong_name", "wrong_owner", "running", "failed", "restarted"]
)
def test_unverified_log_is_not_read(patch, tmp_path):
    value = deepcopy(state())
    if patch == "wrong_name":
        value["Name"] = "other"
    if patch == "wrong_owner":
        value["Config"]["Labels"]["alphadiana.execution"] = "other"
    if patch == "running":
        value["State"]["Status"] = "running"
    if patch == "failed":
        value["State"]["ExitCode"] = 1
    if patch == "restarted":
        value["RestartCount"] = 1
    runtime = Runtime(value)
    with pytest.raises(ValueError):
        decode_native_response(
            SimpleNamespace(stdout=""), runtime, "owned", "execution", log(tmp_path)
        )
    assert runtime.calls == ["inspect"]


def test_process_delivery_has_no_container_fallback():
    with pytest.raises(json.JSONDecodeError):
        decode_native_response(SimpleNamespace(stdout=""), None, "owned", "execution")


def test_malformed_log_is_still_rejected(tmp_path):
    with pytest.raises(json.JSONDecodeError):
        decode_native_response(
            SimpleNamespace(stdout=""),
            Runtime(),
            "owned",
            "execution",
            log(tmp_path, "partial"),
        )


def test_conmon_partial_framing_preserves_exact_payload(tmp_path):
    path = tmp_path / "native.log"
    path.write_bytes(
        b't stdout P {"answer":"hel\nt stderr F diagnostic\n'
        b't stdout F lo","finish_reason":"stop"}\n'
    )
    assert json.loads(read_native_log(path))["answer"] == "hello"


@pytest.mark.parametrize(
    "value",
    [
        b't stdout P {"answer":"partial"}\n',
        b"t stdout F {}",
        b"t stdout ? {}\n",
        b"junk\n",
    ],
)
def test_incomplete_or_unknown_log_framing_is_rejected(tmp_path, value):
    path = tmp_path / "native.log"
    path.write_bytes(value)
    with pytest.raises(ValueError):
        read_native_log(path)


def test_empty_answer_json_is_not_changed_into_another_log_answer():
    runtime = Runtime()
    value = {"answer": "", "finish_reason": "stop"}
    assert (
        decode_native_response(
            SimpleNamespace(stdout=json.dumps(value)), runtime, "owned", "execution"
        )
        == value
    )
    assert runtime.calls == []
