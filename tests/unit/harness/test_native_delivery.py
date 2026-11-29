"""Transport recovery never promotes invalid native execution into evidence."""

import json
import os
from types import SimpleNamespace

import pytest

from alphadiana.harness._native.delivery import (
    decode_native_response,
    read_native_spool,
)


@pytest.fixture
def delivery(tmp_path):
    packet = {"answer": "source", "finish_reason": "stop", "response_json": {}}
    data = json.dumps(packet).encode()
    path = tmp_path / "native.log"
    path.write_bytes(
        b"time stdout P "
        + data[:20]
        + b"\n"
        + b"time stderr F diagnostic\n"
        + b"time stdout F "
        + data[20:]
        + b"\n"
    )
    path.chmod(0o600)
    container = {
        "Name": "/owned",
        "Config": {"Labels": {"alphadiana.execution": "run"}},
        "State": {"Status": "exited", "ExitCode": 0, "OOMKilled": False},
        "RestartCount": 0,
    }
    runtime = SimpleNamespace(
        inspect=lambda *a, **k: SimpleNamespace(stdout=json.dumps([container]))
    )
    result = SimpleNamespace(stdout=data[:10].decode(), returncode=0)
    return path, container, runtime, result, data


def test_truncated_attach_uses_exact_owned_response(delivery):
    path, _, runtime, result, data = delivery
    response = decode_native_response(result, runtime, "owned", "run", path)
    assert response["answer"] == "source"
    details = response["response_json"]["transport_delivery"]
    assert details["resampled"] is False
    assert details["spool_bytes"] == len(data) + 1
    assert len(details["spool_sha256"]) == 64


def test_complete_attach_needs_no_recovery(delivery):
    _, _, _, result, data = delivery
    result.stdout = data.decode()
    assert decode_native_response(result, None, "owned", "run") == json.loads(data)


@pytest.mark.parametrize(
    "change",
    ["name", "label", "running", "exit", "bool_exit", "oom", "restart", "missing_oom"],
)
def test_reject_wrong_identity_or_execution_state(delivery, change):
    path, container, runtime, result, _ = delivery
    if change == "name":
        container["Name"] = "other"
    elif change == "label":
        container["Config"]["Labels"]["alphadiana.execution"] = "other"
    elif change == "running":
        container["State"]["Status"] = "running"
    elif change == "exit":
        container["State"]["ExitCode"] = 1
    elif change == "bool_exit":
        container["State"]["ExitCode"] = False
    elif change == "oom":
        container["State"]["OOMKilled"] = True
    elif change == "missing_oom":
        del container["State"]["OOMKilled"]
    else:
        container["RestartCount"] = 1
    with pytest.raises(ValueError, match="owned successful"):
        decode_native_response(result, runtime, "owned", "run", path)


def test_nonzero_attach_cannot_recover(delivery):
    path, _, runtime, result, _ = delivery
    result.returncode = 1
    with pytest.raises(ValueError, match="successful attach"):
        decode_native_response(result, runtime, "owned", "run", path)


@pytest.mark.parametrize(
    "output", ['{"different":', "diagnostic", '{"answer":"source"}garbage']
)
def test_nonprefix_output_cannot_be_silently_replaced(delivery, output):
    path, _, runtime, result, _ = delivery
    result.stdout = output
    with pytest.raises(ValueError, match="not a prefix"):
        decode_native_response(result, runtime, "owned", "run", path)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"time stdout P {}\n",
        b"time stdout F {}",
        b"bad framing\n",
        b"time stdout X {}\n",
        b"time stdout F {\n",
    ],
)
def test_incomplete_or_corrupt_spool_fails_closed(delivery, data):
    path, _, runtime, result, _ = delivery
    path.write_bytes(data)
    result.stdout = ""
    with pytest.raises(ValueError):
        decode_native_response(result, runtime, "owned", "run", path)


@pytest.mark.parametrize("mode", ["symlink", "hardlink", "public", "fifo"])
def test_unsafe_spool_is_rejected(delivery, mode):
    path, _, _, _, _ = delivery
    if mode == "symlink":
        target = path.with_name("target")
        path.rename(target)
        path.symlink_to(target)
    elif mode == "hardlink":
        os.link(path, path.with_name("alias"))
    elif mode == "fifo":
        path.unlink()
        os.mkfifo(path, 0o600)
    else:
        path.chmod(0o644)
    with pytest.raises((ValueError, OSError)):
        read_native_spool(path)


def test_process_runtime_does_not_recover(delivery):
    path, _, _, result, _ = delivery
    with pytest.raises(json.JSONDecodeError):
        decode_native_response(result, None, "owned", "run", path)


@pytest.mark.parametrize(
    "packet,accepted",
    [
        ({"answer": "source", "finish_reason": "stop"}, True),
        ({"answer": "", "finish_reason": "stop"}, False),
        ({"answer": "source", "finish_reason": "error"}, False),
    ],
)
def test_recovery_still_runs_final_response_validation(monkeypatch, packet, accepted):
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness._native import invocation
    from alphadiana.harness.pi.agent import PiAgent

    roots, removed = [], []

    class Runtime:
        def rootless(self):
            return True

        def image_exists(self, image):
            return True

        def host_loopback_network(self, **kwargs):
            return "none"

        def stop(self, *args, **kwargs):
            pass

        def create(self, image, **kwargs):
            self.name = kwargs["name"]
            args = kwargs["extra_args"]
            self.execution = args[args.index("--label") + 1].split("=", 1)[1]
            path = next(arg[5:] for arg in args if arg.startswith("path="))
            from pathlib import Path

            spool = Path(path)
            roots.append(spool.parent)
            assert spool.stat().st_mode & 0o777 == 0o600
            assert spool.parent.stat().st_mode & 0o777 == 0o700
            assert not any("runtime-logs" in mount for mount in kwargs["volumes"])
            spool.write_bytes(b"time stdout F " + json.dumps(packet).encode() + b"\n")

        def start_attached(self, *args, **kwargs):
            return SimpleNamespace(stdout="{", returncode=0)

        def inspect(self, *args, **kwargs):
            return SimpleNamespace(
                stdout=json.dumps(
                    [
                        {
                            "Name": self.name,
                            "Config": {
                                "Labels": {"alphadiana.execution": self.execution}
                            },
                            "State": {
                                "Status": "exited",
                                "ExitCode": 0,
                                "OOMKilled": False,
                            },
                            "RestartCount": 0,
                        }
                    ]
                )
            )

        def rm(self, name, **kwargs):
            removed.append(name)

    monkeypatch.setattr(invocation, "PodmanCLI", Runtime)
    agent = PiAgent()
    agent.setup(
        {
            "image": "sha256:" + "a" * 64,
            "model": "fixture",
            "api_base": "http://model.invalid/v1",
        }
    )
    try:
        task = BenchmarkTask("task", "public fixture", "private answer")
        if accepted:
            assert agent.solve(task).answer == "source"
        else:
            with pytest.raises(
                invocation.NativeHarnessError, match="protocol.*ValueError"
            ):
                agent.solve(task)
        assert len(removed) == 1
        assert all(not root.exists() for root in roots)
    finally:
        agent.teardown()
