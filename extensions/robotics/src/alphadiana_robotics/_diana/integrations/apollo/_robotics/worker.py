"""Worker process teardown, failure classification, and error types."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

from alphadiana.harness.base import AgentResponse

from ..robotics_slots import SlotsCancelled
from . import facade_attr
from .config import TERMINATE_GRACE_S
from .evidence import verified_episode

_ORIG_VERIFIED_EPISODE = verified_episode


def _infra_reason(exc: BaseException, phase: str, terminating: bool = False) -> str:
    """Name why no verified native outcome exists, for infra-invalid reporting."""
    if terminating or isinstance(exc, SlotsCancelled):
        return "runner_terminated"  # Diana itself received SIGTERM/SIGINT
    named = getattr(exc, "infra_reason", None)
    if isinstance(named, str) and named:
        return named  # e.g. an outside agent failed while Apollo served the episode
    if isinstance(exc, subprocess.TimeoutExpired):
        return "diana_timeout"  # Diana killed the worker at its backstop deadline
    if phase == "evidence":
        return "evidence_invalid"  # the worker exited, but evidence is not VALID
    return "worker_failed"


class _Worker:
    """One in-flight episode worker and the rd-sim launcher it started.

    The worker runs in its own session, so neither a terminal signal nor a
    signal to Diana's process group reaches it. Termination is explicit:
    SIGTERM to the worker group and to its ``rdsim_launch`` processes (which
    forward it to rd-sim and wait for the container teardown), a grace
    period, then ``run_native`` kills whatever remains.
    """

    def __init__(self, invocation: str, port: int | None):
        self.invocation, self.port = invocation, port
        self.process = None

    def _launchers(self) -> list:
        import psutil

        found = []
        for process in psutil.process_iter():
            try:
                if process.uids().real != os.getuid():
                    continue
                command = process.cmdline()
                if not any("rdsim_launch" in part for part in command):
                    continue
                marked = (
                    process.environ().get("ALPHADIANA_PROCESS_INVOCATION")
                    == self.invocation
                )
                on_port = self.port is not None and any(
                    a == "--port" and b == str(self.port)
                    for a, b in zip(command, command[1:])
                )
                if marked or on_port:
                    found.append(process)
            except (psutil.Error, OSError):
                continue
        return found

    def signal(self) -> list:
        """Send SIGTERM to the worker group and its launchers; do not wait."""
        launchers = self._launchers()
        if self.process is not None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for launcher in launchers:
            try:
                launcher.terminate()
            except Exception:
                pass
        return launchers

    def terminate(self, process, grace: float | None = None) -> None:
        """``run_native``'s termination step: SIGTERM, then wait the grace."""
        self.process = process
        launchers = self.signal()
        deadline = time.monotonic() + (TERMINATE_GRACE_S if grace is None else grace)
        while time.monotonic() < deadline:
            if process.poll() is not None and not any(
                launcher.is_running() for launcher in launchers
            ):
                return
            time.sleep(0.5)


def _evidence_at_kill(task, root: Path, driver: str) -> dict:
    verify = facade_attr("verified_episode", verified_episode, _ORIG_VERIFIED_EPISODE)
    try:
        readback, _ = verify(task, root, driver=driver)
    except Exception as exc:  # no or unusable evidence is the expected case
        return {"valid": False, "reason": f"{type(exc).__name__}: {exc}"[:500]}
    return {"valid": True, "native_success": readback.projection.correct}


class ApolloRoboticsProtocolError(ValueError):
    """The run itself is wrong (case, recipe or configuration): stop the run."""

    error_type = "protocol_error"

    def __init__(self, message: str, response: AgentResponse):
        super().__init__(message)
        self.partial_response = response


class ApolloRoboticsExecutionError(RuntimeError):
    """Preserve partial sidecars without turning a stopped worker into a score."""

    error_type = "agent_error"

    def __init__(
        self, message: str, response: AgentResponse, *, error_type="agent_error"
    ):
        super().__init__(message)
        self.partial_response = response
        self.error_type = error_type


def infra_execution_error(
    exc: Exception,
    *,
    task,
    root: Path,
    phase: str,
    driver: str,
    terminating: bool,
    response: AgentResponse,
) -> ApolloRoboticsExecutionError:
    """Record an infra-invalid episode outcome and wrap its runtime error."""
    # No verified native outcome exists, so this episode is
    # infrastructure-invalid: unscored and outside every success rate.
    response.answer = None
    response.metadata["robotics_outcome"] = "infra_invalid"
    response.metadata["infra_reason"] = _infra_reason(exc, phase, terminating)
    if isinstance(exc, subprocess.TimeoutExpired):
        # Audit only: whether the killed episode had already left a
        # VALID native verdict (a too-tight deadline would hide it).
        response.metadata["evidence_at_kill"] = _evidence_at_kill(task, root, driver)
    if response.metadata["infra_reason"] == "runner_terminated":
        error_type = "runtime_error"  # the run stopped, not the agent
    elif isinstance(exc, subprocess.TimeoutExpired):
        error_type = "timeout"
    else:
        error_type = "agent_error"
    return ApolloRoboticsExecutionError(str(exc), response, error_type=error_type)


def capture_artifacts(
    directory: Path, artifact_root: Path, response: AgentResponse
) -> None:
    """Attach all regular files produced in the worker directory to the response."""
    try:
        response.artifact_manifest = {
            "files": {
                "apollo_" + p.relative_to(directory).as_posix(): p.relative_to(
                    artifact_root
                ).as_posix()
                for p in directory.rglob("*")
                if p.is_file() and not p.is_symlink()
            }
        }
    except OSError as exc:
        response.metadata["artifact_capture_error"] = str(exc)
