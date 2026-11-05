"""Native ownership changes preserve runtime lookup and protected evidence."""

import json
import pickle
import subprocess
import sys
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native import configuration as native_configuration, evidence as native_evidence
from alphadiana.harness._native import invocation as canonical
from alphadiana.harness._native import invocation as legacy
from alphadiana.harness.pi.agent import PiAgent


CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture",
    "api_base": "http://fixture.invalid/v1",
}


def test_native_classes_and_extracted_objects_have_canonical_identity():
    assert legacy is canonical
    assert PiAgent.__bases__ == (canonical.NativePodmanAgent,)
    for name in (
        "relative_file",
        "tree_digest",
        "validate_config",
        "_validate_pi_thinking",
        "IMAGE",
        "AGENTS",
        "FIELDS",
        "PI_THINKING_LEVELS",
    ):
        assert getattr(legacy, name) is getattr(native_configuration, name)
    assert legacy._partial_response is native_evidence._partial_response
    payload = pickle.dumps(canonical.NativeHarnessError("fixture"), protocol=0)
    old = payload.replace(b"alphadiana.harness._native.invocation", b"alphadiana.harness._internal.podman_agent")
    assert old != payload
    with pytest.raises(ModuleNotFoundError, match="alphadiana.harness._internal"):
        pickle.loads(old)
    restored = pickle.loads(payload)
    assert type(restored) is canonical.NativeHarnessError
    assert str(restored) == "fixture"


def test_canonical_runtime_and_evidence_patches_reach_actual_solve(monkeypatch):
    calls = []

    class Runtime:
        def rootless(self):
            return True

        def host_loopback_network(self, *, timeout=None):
            return "slirp4netns:allow_host_loopback=true"

        def image_exists(self, image):
            assert image == CONFIG["image"]
            return True

        def create(self, image, **kwargs):
            calls.append(("create", kwargs["name"]))

        def start_attached(self, name, **kwargs):
            calls.append(("start", name))
            return SimpleNamespace(
                stdout=json.dumps({"trajectory": [{"role": "assistant"}]})
            )

    partial = object()
    monkeypatch.setattr(legacy, "PodmanCLI", Runtime)
    monkeypatch.setattr(legacy, "_partial_response", lambda *args, **kwargs: partial)
    monkeypatch.setattr(
        legacy, "remove_container", lambda runtime, name: calls.append(("remove", name))
    )
    subject = PiAgent()
    subject.setup(CONFIG)
    with pytest.raises(canonical.NativeHarnessError) as caught:
        subject.solve(BenchmarkTask("task", "public input", None))
    assert caught.value.partial_response is partial
    assert caught.value.error_type == "native_harness_protocol"
    assert [kind for kind, _ in calls] == ["create", "start", "remove"]
    assert len({name for _, name in calls}) == 1
    subject.teardown()
    assert len(calls) == 3
    marker = object()
    monkeypatch.setattr(legacy, "run_bridge", marker)
    assert canonical.NativePodmanAgent.solve.__globals__["run_bridge"] is marker


def test_partial_evidence_keeps_failure_and_redacts_without_mutating_source():
    payload = {
        "answer": "untrusted secret-value",
        "trajectory": [{"role": "assistant", "content": "secret-value"}],
        "token_usage": {"output_tokens": 4},
    }
    result = native_evidence._partial_response(
        payload,
        runtime_metadata={"runtime": "process"},
        isolation="host_process_workspace",
        elapsed=0.25,
        credentials=("secret-value",),
    )
    assert result.answer is None and result.finish_reason == "native_protocol_failure"
    assert result.trajectory == [{"role": "assistant", "content": "<redacted>"}]
    assert result.token_usage == {"output_tokens": 4}
    assert result.metadata == {"runtime": "process", "native_partial": True}
    assert result.wall_time_sec == 0.25
    assert result.sandbox_metadata == {"isolation_mode": "host_process_workspace"}
    assert "secret-value" not in json.dumps(result.response_json)
    assert payload["trajectory"][0]["content"] == "secret-value"


@pytest.mark.parametrize("old_first", [False, True])
def test_native_import_order_and_cold_configuration(old_first):
    code = f"""
import importlib,importlib.abc,sys
class Block(importlib.abc.MetaPathFinder):
 def find_spec(self, name, path=None, target=None):
  assert name.split('.')[0] not in {{'alphaapollo','alphahebe','torch','httpx','psutil'}},name
sys.meta_path.insert(0,Block())
config=importlib.import_module('alphadiana.harness._native.configuration')
config.validate_config({CONFIG!r})
assert 'alphadiana.harness._native.invocation' not in sys.modules
assert 'alphacore.execution.container_runtime.podman_cli' not in sys.modules
names=['configuration','invocation']
if not {old_first!r}: names.reverse()
a,b=(importlib.import_module('alphadiana.harness._native.'+name) for name in names)
assert a.validate_config is b.validate_config is config.validate_config
assert 'alphadiana.harness._internal.training' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stdout + result.stderr
