"""CPU-only real Podman delivery; no model, network or benchmark evaluation.

Set DIANA_DELIVERY_TEST_IMAGE to an installed pinned Pi image. Optionally set
DIANA_DELIVERY_TEST_PACKET to a protected captured JSON packet for large replay.
"""

import json
import os
from pathlib import Path

import pytest
from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanResult

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native import invocation
from alphadiana.harness.pi.agent import PiAgent

EMITTER = """import json,sys
json.load(sys.stdin)
data=open('/packet.json','rb').read()
sys.stdout.buffer.write(data)
sys.stdout.buffer.flush()
sys.exit(int(sys.argv[1]))
"""


@pytest.mark.parametrize("exit_code", [0, 1])
def test_real_container_large_response_and_attach_loss(
    tmp_path, monkeypatch, exit_code
):
    image = os.environ.get("DIANA_DELIVERY_TEST_IMAGE")
    if not image:
        pytest.skip("Explicit installed pinned Pi image required")
    original = os.environ.get("DIANA_DELIVERY_TEST_PACKET")
    if original:
        packet = Path(original).resolve()
    else:
        packet = tmp_path / "packet.json"
        packet.write_text(
            json.dumps(
                {
                    "answer": "source",
                    "finish_reason": "stop",
                    "response_json": {"trace": "x" * 4_000_000},
                }
            )
        )
    expected = json.loads(packet.read_bytes())
    calls, removed = [], []

    class Runtime(PodmanCLI):
        def host_loopback_network(self, **kwargs):
            return "none"

        def create(self, image, **kwargs):
            calls.append(kwargs)
            kwargs["command"] = ["/usr/local/bin/python", "-c", EMITTER, str(exit_code)]
            kwargs["volumes"].append(f"{packet}:/packet.json:ro")
            return super().create(image, **kwargs)

        def start_attached(self, *args, **kwargs):
            result = super().start_attached(*args, **kwargs)
            # Deterministically simulate attach delivery loss after real execution.
            return PodmanResult(
                result.argv, result.returncode, result.stdout[:17], result.stderr
            )

        def rm(self, name, **kwargs):
            result = super().rm(name, **kwargs)
            removed.append(name)
            return result

    monkeypatch.setattr(invocation, "PodmanCLI", Runtime)
    agent = PiAgent()
    agent.setup(
        {
            "image": image,
            "model": "offline-fixture",
            "api_base": "http://model.invalid/v1",
            "timeout": 60,
        }
    )
    try:
        task = BenchmarkTask(
            "transport-replay", "public fixture", "not sent to container"
        )
        if exit_code:
            with pytest.raises(invocation.NativeHarnessError, match="container"):
                agent.solve(task)
        else:
            result = agent.solve(task)
            assert result.answer == expected["answer"]
            assert result.trajectory == expected.get("trajectory", [])
            assert result.token_usage == expected.get("token_usage", {})
            assert result.response_json["transport_delivery"]["resampled"] is False
            assert (
                result.response_json["transport_delivery"]["attach_stdout_chars"] <= 17
            )
        assert len(calls) == len(removed) == 1
        assert "--log-driver=k8s-file" in calls[0]["extra_args"]
        assert all("runtime-logs" not in mount for mount in calls[0]["volumes"])
    finally:
        agent.teardown()
