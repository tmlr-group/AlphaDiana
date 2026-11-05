"""Task-budget exhaustion and daemon failure are distinct native outcomes."""

import json
import subprocess
from dataclasses import asdict

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphadiana.harness._native import invocation as native
from alphadiana.harness.deepseek_harness.agent import DeepSeekHarnessAgent
from alphadiana.harness.pi.agent import PiAgent


@pytest.mark.parametrize("agent_class", [PiAgent, DeepSeekHarnessAgent])
@pytest.mark.parametrize(
    "failure",
    ["before", "during", "command_timeout", "exit_124", "daemon_error", "unlimited"],
)
def test_network_preflight_preserves_task_deadline_contract(
    monkeypatch, agent_class, failure
):
    clock = [0.0]
    times = []
    calls = []

    def monotonic():
        times.append(clock[0])
        if failure == "before" and len(times) > 1:
            clock[0] = 2.0
        return clock[0]

    def command(argv, **kwargs):
        calls.append((argv, kwargs["timeout"]))
        assert argv == ["podman", "info", "--format=json"]
        if failure in {"command_timeout", "unlimited"}:
            raise subprocess.TimeoutExpired(
                argv, kwargs["timeout"], stderr="private diagnostic"
            )
        if failure == "during":
            clock[0] = 2.0
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"version": {"Version": "6.0.2"}}), ""
            )
        return subprocess.CompletedProcess(
            argv, 124 if failure == "exit_124" else 125, "", "private diagnostic"
        )

    class Runtime(PodmanCLI):
        def __init__(self):
            super().__init__(runner=command)

        def rootless(self):
            return True

        def image_exists(self, image):
            return True

        def create(self, *args, **kwargs):
            pytest.fail("No container may be created after failed network preflight")

        def stop(self, *args, **kwargs):
            pytest.fail("No container ownership was acquired")

        def rm(self, *args, **kwargs):
            pytest.fail("No container ownership was acquired")

    monkeypatch.setattr(native, "PodmanCLI", Runtime)
    monkeypatch.setattr(native.time, "monotonic", monotonic)
    agent = agent_class()
    config = {
        "image": "sha256:" + "a" * 64,
        "model": "fixture-v1",
        "api_base": "http://fixture.invalid/v1",
        "timeout": None if failure == "unlimited" else 1,
    }
    if failure == "unlimited" and agent_class is DeepSeekHarnessAgent:
        with pytest.raises(ValueError, match="timeout=None"):
            agent.setup(config)
        assert calls == []
        return
    agent.setup(config)
    monkeypatch.setattr(
        native.tempfile,
        "TemporaryDirectory",
        lambda **kwargs: pytest.fail(
            "No workspace may be allocated before network admission"
        ),
    )
    task = BenchmarkTask("task", "public", "private")
    if failure in {"before", "during", "command_timeout"}:
        response = agent.solve(task)
        assert response.answer is None and response.finish_reason == "timeout"
        assert response.metadata["native_harness_timeout_scored_zero"] is True
        assert response.metadata["podman_network"] == (
            "pasta" if failure == "during" else None
        )
    else:
        with pytest.raises(PodmanError) as error:
            agent.solve(task)
        assert error.value.result.returncode == (
            125 if failure == "daemon_error" else 124
        )
        assert isinstance(error.value.__cause__, subprocess.TimeoutExpired) is (
            failure == "unlimited"
        )
    assert len(calls) == (0 if failure == "before" else 1)
    if calls:
        assert calls[0][1] == (60 if failure == "unlimited" else 1)
    assert agent._containers == set()
    agent.teardown()


@pytest.mark.parametrize("agent_class", [PiAgent, DeepSeekHarnessAgent])
@pytest.mark.parametrize("enabled", [None, True, False])
def test_training_network_deadline_preserves_capture_admission(
    monkeypatch, agent_class, enabled
):
    from alphadiana.harness.capture import endpoint as capture_endpoint
    from tests.unit.harness.test_pi_training import plan

    def endpoint(*args, **kwargs):
        pytest.fail("No capture endpoint may be allocated before network admission")

    def command(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    class Runtime(PodmanCLI):
        def __init__(self):
            super().__init__(runner=command)

        def rootless(self):
            return True

        def image_exists(self, image):
            return True

        def create(self, *args, **kwargs):
            pytest.fail("Network preflight exhausted the task budget")

        def stop(self, *args, **kwargs):
            pytest.fail("No container ownership was acquired")

        def rm(self, *args, **kwargs):
            pytest.fail("No container ownership was acquired")

    monkeypatch.setattr(native, "PodmanCLI", Runtime)
    monkeypatch.setattr(capture_endpoint, "TokenCaptureEndpoint", endpoint)
    monkeypatch.setattr(native.tempfile, "TemporaryDirectory", endpoint)
    agent = agent_class()
    agent.setup(
        {
            "image": "sha256:" + "a" * 64,
            "model": "fixture-v1",
            "api_base": "http://fixture.invalid/v1",
            "timeout": 1,
            "training": {
                **asdict(plan()),
                **({} if enabled is None else {"enabled": enabled}),
            },
        }
    )
    task = BenchmarkTask("task-a", "public", None, metadata={"sample_index": 0})
    if enabled is False:
        response = agent.solve(task)
        assert response.answer is None and response.finish_reason == "timeout"
        assert response.metadata["native_harness_timeout_scored_zero"] is True
    else:
        with pytest.raises(native.NativeHarnessError) as error:
            agent.solve(task)
        assert error.value.error_type == "native_harness_training_timeout"
    assert agent._containers == set()
    agent.teardown()
