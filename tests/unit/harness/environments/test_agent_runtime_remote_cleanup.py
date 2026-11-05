"""Remote Podman cleanup must not mistake a macOS client for its Linux VM."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.harness.environments.container_runtime import agent_runtime as runtime
from alphacore.execution.container_runtime.podman_cli import (
    PodmanCLI,
    PodmanError,
    PodmanResult,
)


CONTAINER = "a" * 64


class Transport:
    def __init__(self, *, fail=None):
        self.calls = []
        self.fail = fail
        self.error = RuntimeError("constructed " + str(fail) + " transport failure")
        self.startup_error = PodmanError(
            PodmanResult(
                ("podman", "exec", CONTAINER, "mkdir"), 1, "", "Permission denied"
            )
        )

    def _run(self, *args, **kwargs):
        return SimpleNamespace(returncode=0, stdout="")

    def run(self, *args, **kwargs):
        return SimpleNamespace(stdout=CONTAINER)

    def inspect(self, *args, **kwargs):
        return SimpleNamespace(returncode=0, stdout=json.dumps([{}]))

    def exec(self, *args, **kwargs):
        raise self.startup_error

    def logs(self, *args, **kwargs):
        return SimpleNamespace(stdout="retained startup log")

    def stop(self, container, **kwargs):
        self.calls.append(("stop", container, kwargs["check"]))
        if self.fail == "stop":
            raise self.error

    def rm(self, container, **kwargs):
        self.calls.append(("rm", container, kwargs["check"]))
        if self.fail == "rm":
            raise self.error


def absent_proc(monkeypatch, tmp_path, platform):
    monkeypatch.setattr(sys, "platform", platform)
    original_iterdir = Path.iterdir

    def iterdir(path):
        if path == Path("/proc"):
            return original_iterdir(tmp_path / "absent-proc")
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_remote_cleanup_removes_container_without_local_proc(
    monkeypatch, tmp_path, platform
):
    absent_proc(monkeypatch, tmp_path, platform)
    transport = Transport()
    owner = runtime.PodmanAgentRuntime(runtime=transport)
    owner._container_id = CONTAINER
    owner.cleanup(check=True)
    assert transport.calls == [("stop", CONTAINER, True), ("rm", CONTAINER, True)]
    assert owner.container_id == ""
    owner.cleanup(check=True)
    assert len(transport.calls) == 2


@pytest.mark.parametrize("failed_operation", ["stop", "rm"])
def test_remote_cleanup_preserves_transport_failure(
    monkeypatch, tmp_path, failed_operation
):
    absent_proc(monkeypatch, tmp_path, "darwin")
    transport = Transport(fail=failed_operation)
    owner = runtime.PodmanAgentRuntime(runtime=transport)
    owner._container_id = CONTAINER
    with pytest.raises(RuntimeError) as raised:
        owner.cleanup(check=True)
    assert raised.value is transport.error
    assert transport.calls == [("stop", CONTAINER, True), ("rm", CONTAINER, True)]
    if failed_operation == "rm":
        assert owner.container_id == CONTAINER  # Unconfirmed removal remains owned.


def test_startup_failure_keeps_original_error_after_remote_cleanup(
    monkeypatch, tmp_path
):
    absent_proc(monkeypatch, tmp_path, "darwin")
    transport = Transport()
    owner = runtime.PodmanAgentRuntime(runtime=transport)
    spec = runtime.PodmanAgentSpec("fixture", "sha256:fixture", "", None)
    with pytest.raises(runtime.PodmanAgentRuntimeError) as raised:
        owner.start(spec)
    assert raised.value.__cause__ is transport.startup_error
    assert raised.value.payload["podman_result"]["stderr"] == "Permission denied"
    assert raised.value.payload["logs"] == "retained startup log"
    assert transport.calls == [("stop", CONTAINER, False), ("rm", CONTAINER, False)]
    assert owner.container_id == ""


def test_linux_missing_proc_is_not_silently_accepted(monkeypatch, tmp_path):
    absent_proc(monkeypatch, tmp_path, "linux")
    with pytest.raises(FileNotFoundError):
        runtime._proc_rows()


def test_linux_proc_still_reads_parent_and_command(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    process = tmp_path / "proc" / "123"
    process.mkdir(parents=True)
    (process / "stat").write_text("123 (conmon) S 7 0 0\n")
    (process / "cmdline").write_bytes(
        b"/usr/bin/conmon\x00--cid\x00" + CONTAINER.encode()
    )
    original_path = runtime.Path
    monkeypatch.setattr(
        runtime,
        "Path",
        lambda p: tmp_path / "proc" if p == "/proc" else original_path(p),
    )
    assert runtime._proc_rows() == {123: (7, "/usr/bin/conmon --cid " + CONTAINER)}


@pytest.mark.parametrize(
    "budget,grace", [(30.0, 25), (10.0, 5), (9.5, 4), (1.5, 0), (0.5, 0)]
)
def test_stop_grace_leaves_transport_time_inside_command_deadline(
    monkeypatch, budget, grace
):
    monkeypatch.setattr(sys, "platform", "darwin")
    calls = []

    def run(command, **kwargs):
        calls.append(command[1])
        assert kwargs["timeout"] == budget
        if command[1] == "stop":
            requested_grace = int(command[command.index("-t") + 1])
            # Model the observed engine: it consumes its TERM grace before the
            # force-stop response can complete. Equal deadlines cannot succeed.
            if requested_grace >= kwargs["timeout"]:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            assert requested_grace == grace
        return subprocess.CompletedProcess(command, 0, "", "")

    owner = runtime.PodmanAgentRuntime(runtime=PodmanCLI(runner=run))
    owner._container_id = CONTAINER
    owner._spec = runtime.PodmanAgentSpec(
        "fixture", "sha256:fixture", "", None, cleanup_timeout=budget
    )
    owner.cleanup(check=True)
    assert calls == ["stop", "rm"]
    assert owner.container_id == ""


def test_stop_transport_timeout_is_not_masked_by_successful_removal(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    calls = []

    def run(command, **kwargs):
        calls.append(command[1])
        if command[1] == "stop":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, 0, "", "")

    owner = runtime.PodmanAgentRuntime(runtime=PodmanCLI(runner=run))
    owner._container_id = CONTAINER
    with pytest.raises(PodmanError) as raised:
        owner.cleanup(check=True)
    assert raised.value.result.returncode == 124
    assert calls == ["stop", "rm"]
    assert owner.container_id == ""


def test_invalid_stop_grace_still_attempts_owned_removal(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    transport = Transport()
    owner = runtime.PodmanAgentRuntime(runtime=transport)
    owner._container_id = CONTAINER
    owner._spec = runtime.PodmanAgentSpec(
        "fixture", "sha256:fixture", "", None, cleanup_timeout=float("nan")
    )
    with pytest.raises(ValueError):
        owner.cleanup(check=True)
    assert transport.calls == [("rm", CONTAINER, True)]
