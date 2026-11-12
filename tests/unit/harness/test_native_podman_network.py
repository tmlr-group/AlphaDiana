"""Server transport compatibility never changes explicit network policy."""

import json
import subprocess

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphadiana.harness._native import invocation as native_invocation
from alphadiana.harness.pi.agent import PiAgent

IMAGE = "sha256:" + "a" * 64
CONFIG = {"image": IMAGE, "model": "fixture", "api_base": "http://model.invalid/v1"}


def runtime(payload, *, failed=False):
    calls = []

    def execute(argv, **kwargs):
        calls.append(argv)
        command = argv[1:]
        if command == ["info", "--format", "{{.Host.Security.Rootless}}"]:
            text = "true"
        elif command == ["info", "--format=json"]:
            return subprocess.CompletedProcess(
                argv, 125 if failed else 0, payload, "probe failed" if failed else ""
            )
        elif command[:2] == ["image", "inspect"]:
            text = ""
        elif command[0] == "create":
            text = "owned"
        elif command[0] == "start":
            text = json.dumps({"answer": "done", "finish_reason": "completed"})
        elif command[0] in {"stop", "rm"}:
            text = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(argv, 0, text, "")

    return PodmanCLI(runner=execute), calls


@pytest.mark.parametrize(
    ("version", "network"),
    [
        ("3.4.7", "slirp4netns:allow_host_loopback=true"),
        ("4.9.5", "slirp4netns:allow_host_loopback=true"),
        ("5.8.2", "slirp4netns:allow_host_loopback=true"),
        ("6.0.2", "pasta"),
    ],
)
def test_server_version_selects_native_network_before_create(
    monkeypatch, version, network
):
    # A different client version must not choose the remote engine's transport.
    cli, calls = runtime(
        json.dumps({"version": {"Version": version}, "Client": {"Version": "99.0.0"}})
    )
    monkeypatch.setattr(native_invocation, "PodmanCLI", lambda: cli)
    agent = PiAgent()
    agent.setup(CONFIG)
    try:
        response = agent.solve(BenchmarkTask("network", "public", "private"))
    finally:
        agent.teardown()
    created = next(call for call in calls if call[1] == "create")
    assert created[created.index("--network") + 1] == network
    assert "--read-only" in created and "--cap-drop=ALL" in created
    assert "--security-opt=no-new-privileges" in created
    assert response.metadata["podman_network"] == network
    assert response.answer == "done"
    assert calls.index(["podman", "info", "--format=json"]) < calls.index(created)
    assert ["podman", "--version"] not in calls


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "null",
        "[]",
        "{}",
        '{"Client":{"Version":"6.0.2"}}',
        '{"version":{"Version":null}}',
        '{"version":{"Version":"6"}}',
        '{"version":{"Version":"6.0.2 unknown"}}',
        '{"version":{"Version":"0.0.1"}}',
        '{"version":{"Version":"7.0.0"}}',
    ],
)
def test_unreadable_or_unqualified_server_refuses_before_create(monkeypatch, payload):
    cli, calls = runtime(payload)
    monkeypatch.setattr(native_invocation, "PodmanCLI", lambda: cli)
    agent = PiAgent()
    agent.setup(CONFIG)
    with pytest.raises(ValueError, match="Podman server"):
        agent.solve(BenchmarkTask("refused", "public", "private"))
    assert not any(call[1] in {"create", "start"} for call in calls)


def test_failed_server_probe_does_not_fall_back_or_create(monkeypatch):
    cli, calls = runtime("", failed=True)
    monkeypatch.setattr(native_invocation, "PodmanCLI", lambda: cli)
    agent = PiAgent()
    agent.setup(CONFIG)
    with pytest.raises(PodmanError, match="probe failed"):
        agent.solve(BenchmarkTask("refused", "public", "private"))
    assert not any(call[1] in {"create", "start"} for call in calls)


@pytest.mark.parametrize(
    "network", ["none", "host", "slirp4netns:allow_host_loopback=true", "pasta"]
)
def test_generic_explicit_network_is_not_rewritten(network):
    cli, calls = runtime("invalid and must not be queried")
    cli.create(IMAGE, network=network)
    assert len(calls) == 1
    assert calls[0][calls[0].index("--network") + 1] == network


@pytest.mark.parametrize(
    "network", ["host", "slirp4netns:allow_host_loopback=true", "pasta"]
)
def test_measurement_explicit_transport_is_preserved(network):
    from alphadiana.measurement.runtime import MeasurementConfig, _ModelTransport

    assert (
        MeasurementConfig(
            "fixture", "http://model.invalid/v1", IMAGE, transport_network=network
        ).transport_network
        == network
    )
    transport = _ModelTransport(network)
    assert transport.host_loopback_network() == network
    captured = []

    def execute(argv, **kwargs):
        captured.append(argv)
        return subprocess.CompletedProcess(argv, 0, "owned", "")

    transport._runner = execute
    transport.create(IMAGE, network="some-native-default", extra_args=["--read-only"])
    assert captured[0][captured[0].index("--network") + 1] == network
    assert "--read-only" in captured[0] and "--memory=1g" in captured[0]
    assert "--pids-limit=256" in captured[0]


@pytest.mark.parametrize(
    "network", ["host", "slirp4netns:allow_host_loopback=true", "pasta"]
)
def test_measurement_replaces_default_transport_before_version_admission(
    monkeypatch, network, tmp_path
):
    import tempfile
    import time

    from alphadiana.measurement import sandbox
    from alphadiana.measurement.contracts import JudgmentRequest
    from alphadiana.measurement.runtime import MeasurementConfig, MeasurementJudge

    # Model Darwin's default temporary-directory alias on any POSIX runner.
    private = tmp_path / "private"
    private.mkdir()
    alias = tmp_path / "temp-alias"
    alias.symlink_to(private, target_is_directory=True)
    monkeypatch.setattr(tempfile, "tempdir", str(alias))

    cli, calls = runtime("not a version response; explicit transport must not query it")

    def initialize(self, **kwargs):
        self.binary = "podman"
        self.default_timeout = 60.0
        self._runner = cli._runner

    class ToolServer:
        url = "http://127.0.0.1:1234"
        session_token = "fixture"
        records = ()
        events = ()

        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(PodmanCLI, "__init__", initialize)
    monkeypatch.setattr(sandbox, "PythonSandbox", lambda **kwargs: object())
    monkeypatch.setattr(sandbox, "ToolServer", ToolServer)
    judge = MeasurementJudge(
        MeasurementConfig(
            "fixture", "http://model.invalid/v1", IMAGE, transport_network=network
        ),
        arm="pi",
    )
    monkeypatch.setattr(judge, "_verify_image", lambda remaining: None)
    request = JudgmentRequest(
        "b" * 40,
        "item",
        0,
        "Compute two plus two",
        "exactMatch",
        "4",
        solver_id="solver",
        solver_trajectory_ref="solver://sha256/" + "c" * 64,
        solver_trajectory=({"role": "assistant", "content": "four"},),
    )
    response, records = judge._pi(request, "d" * 32, time.monotonic())
    assert response.answer == "done" and records == []
    assert response.metadata["podman_network"] == network
    created = next(call for call in calls if call[1] == "create")
    assert created[created.index("--network") + 1] == network
    assert not any(call[1:] == ["info", "--format=json"] for call in calls)


@pytest.mark.parametrize("spent", [0.25, 1.0])
def test_network_preflight_uses_task_budget_and_refuses_late_result(monkeypatch, spent):
    clock = [100.0]
    cli, calls = runtime('{"version":{"Version":"6.0.2"}}')
    original = cli._runner
    timeouts = []

    def execute(argv, **kwargs):
        if argv[1:] == ["info", "--format=json"]:
            timeouts.append(kwargs["timeout"])
            clock[0] += spent
        return original(argv, **kwargs)

    cli._runner = execute
    monkeypatch.setattr(native_invocation, "PodmanCLI", lambda: cli)
    monkeypatch.setattr(native_invocation.time, "monotonic", lambda: clock[0])
    agent = PiAgent()
    agent.setup({**CONFIG, "timeout": 1})
    try:
        if spent == 1:
            response = agent.solve(BenchmarkTask("late", "public", "private"))
            assert response.answer is None and response.finish_reason == "timeout"
            assert response.metadata["native_harness_timeout_scored_zero"] is True
            assert not any(call[1] in {"create", "start"} for call in calls)
        else:
            assert (
                agent.solve(BenchmarkTask("bound", "public", "private")).answer
                == "done"
            )
        assert timeouts == [1.0]
        assert agent._containers == set()
    finally:
        agent.teardown()


def test_expired_task_refuses_before_network_probe_or_workspace(monkeypatch):
    cli, calls = runtime('{"version":{"Version":"6.0.2"}}')
    monkeypatch.setattr(native_invocation, "PodmanCLI", lambda: cli)
    agent = PiAgent()
    agent.setup({**CONFIG, "timeout": 1})
    calls.clear()
    times = iter([100.0, 101.0, 101.0])
    monkeypatch.setattr(native_invocation.time, "monotonic", lambda: next(times))
    monkeypatch.setattr(
        native_invocation.tempfile,
        "TemporaryDirectory",
        lambda **kwargs: pytest.fail("workspace created"),
    )
    try:
        response = agent.solve(BenchmarkTask("expired", "public", "private"))
        assert response.answer is None and response.finish_reason == "timeout"
        assert response.metadata["native_harness_timeout_scored_zero"] is True
        assert calls == [] and agent._containers == set()
    finally:
        agent.teardown()
