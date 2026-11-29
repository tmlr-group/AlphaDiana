"""One-way, label-isolated execution of the protected Bio grader image."""

from __future__ import annotations

import json
import math
import os
import re
import selectors
import subprocess
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from .metrics import AggregateMetrics
from .models import RankingSubmission


class EvaluationSandboxError(RuntimeError):
    """A deliberately redacted evaluator failure."""


class EvaluationSandboxUnavailable(EvaluationSandboxError):
    """The protected container runtime could not execute or clean up a request."""


class AggregateRunner(Protocol):
    def __call__(self, request: Mapping[str, object]) -> Mapping[str, object]: ...


@dataclass(frozen=True)
class PodmanEvaluationSandbox:
    """Run a digest-pinned evaluator without network, mounts, or write access."""

    image: str
    entrypoint: str = "/opt/perturb-hd/bin/evaluate"
    timeout_seconds: float = 120.0
    max_input_bytes: int = 16 * 1024 * 1024
    max_output_bytes: int = 64 * 1024
    memory: str = "1g"
    cpus: float | None = 1.0
    cpu_affinity: str | None = None
    pids_limit: int = 64
    executable: str = "podman"

    def __post_init__(self) -> None:
        digest = self.image.rsplit("@sha256:", 1)
        if (
            len(digest) != 2
            or not digest[0]
            or digest[0].startswith("-")
            or re.fullmatch(r"[0-9a-f]{64}", digest[1]) is None
        ):
            raise ValueError("evaluator image must be pinned by a sha256 digest")
        if not self.entrypoint.startswith("/"):
            raise ValueError("evaluator entrypoint must be an absolute image path")
        if self.timeout_seconds <= 0 or self.max_input_bytes <= 0 or self.max_output_bytes <= 0:
            raise ValueError("sandbox limits must be positive")
        if (self.cpus is None) == (self.cpu_affinity is None):
            raise ValueError("configure exactly one CPU quota or CPU affinity")
        if self.cpus is not None and (
            isinstance(self.cpus, bool)
            or not isinstance(self.cpus, (int, float))
            or not math.isfinite(self.cpus)
            or self.cpus <= 0
        ):
            raise ValueError("container CPU quota must be positive")
        if (
            self.cpu_affinity is not None
            and re.fullmatch(r"[0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*", self.cpu_affinity)
            is None
        ):
            raise ValueError("CPU affinity must be a numeric CPU list")
        if self.pids_limit <= 0 or re.fullmatch(r"[1-9][0-9]*[kKmMgG]", self.memory) is None:
            raise ValueError("container resource limits must be positive and bounded")
        if not self.executable or self.executable.startswith("-") or "\x00" in self.executable:
            raise ValueError("container executable must be non-empty")

    def __call__(self, request: Mapping[str, object]) -> Mapping[str, object]:
        try:
            payload = json.dumps(request, allow_nan=False, separators=(",", ":")).encode()
        except (TypeError, ValueError):
            raise EvaluationSandboxError("evaluator request is not valid JSON") from None
        return self.run_bytes(payload)

    def run_bytes(self, payload: bytes) -> Mapping[str, object]:
        """Execute a pre-serialized UTF-8 JSON request payload without re-encoding."""
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("evaluator request payload must be bytes")
        data = bytes(payload)
        if len(data) > self.max_input_bytes:
            raise EvaluationSandboxError("evaluator request exceeds size limit")
        container_name = f"alphaapollo-bio-grader-{uuid.uuid4().hex}"
        command = list(self.command(container_name=container_name))
        process: subprocess.Popen[bytes] | None = None
        try:
            process = subprocess.Popen(  # noqa: S603 - fixed production command
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
            )
            assert process.stdin is not None and process.stdout is not None
            output = _bounded_exchange(
                process, data, self.timeout_seconds, self.max_output_bytes
            )
        except (OSError, subprocess.SubprocessError):
            raise EvaluationSandboxUnavailable(
                "protected evaluator could not be executed"
            ) from None
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            _force_remove_container(self.executable, container_name)
        assert process is not None
        if process.returncode == 125:
            raise EvaluationSandboxUnavailable("protected evaluator runtime is unavailable")
        if process.returncode != 0:
            raise EvaluationSandboxError("protected evaluator failed")
        try:
            result = json.loads(output)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise EvaluationSandboxError(
                "protected evaluator returned invalid aggregate JSON"
            ) from None
        if not isinstance(result, dict):
            raise EvaluationSandboxError("protected evaluator returned invalid aggregate JSON")
        return result

    def command(self, *, container_name: str | None = None) -> tuple[str, ...]:
        """Return the fixed, inspectable container security boundary."""

        command = [
            self.executable,
            "run",
            "--rm",
            "--interactive",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            f"--pids-limit={self.pids_limit}",
            f"--memory={self.memory}",
        ]
        if container_name is not None:
            command.append(f"--name={container_name}")
        if self.cpus is not None:
            command.append(f"--cpus={self.cpus}")
        command.extend(("--entrypoint", self.entrypoint, self.image))
        if self.cpu_affinity is not None:
            command[0:0] = ("taskset", "--cpu-list", self.cpu_affinity)
        return tuple(command)


def run_aggregate(
    runner: AggregateRunner,
    submissions: Mapping[str, RankingSubmission],
) -> dict[str, AggregateMetrics]:
    """Submit a batch and accept only the strict aggregate response schema."""
    if not submissions or any(not _safe_name(name) for name in submissions):
        raise ValueError("submission names must be non-empty safe identifiers")
    request = {
        "schema_version": 1,
        "submissions": {name: submission.to_wire() for name, submission in submissions.items()},
    }
    try:
        raw = runner(request)
    except EvaluationSandboxError:
        raise
    except Exception:
        # An injected transport must not accidentally surface evaluator stderr,
        # hidden paths, labels, or candidate-level diagnostics.
        raise EvaluationSandboxError("protected evaluator failed") from None
    if (
        not isinstance(raw, Mapping)
        or set(raw) != {"schema_version", "aggregates"}
        or raw["schema_version"] != 1
    ):
        raise EvaluationSandboxError("protected evaluator returned an unexpected schema")
    aggregates = raw["aggregates"]
    if not isinstance(aggregates, dict) or set(aggregates) != set(submissions):
        raise EvaluationSandboxError("protected evaluator returned an unexpected aggregate set")
    result: dict[str, AggregateMetrics] = {}
    for name, value in aggregates.items():
        if not isinstance(value, dict) or set(value) != {"recall_at_budget", "recall_at_fdr"}:
            raise EvaluationSandboxError("protected evaluator returned non-aggregate fields")
        budget = _metric(value["recall_at_budget"])
        fdr = _metric(value["recall_at_fdr"])
        result[name] = AggregateMetrics(budget, fdr)
    return result


def _bounded_exchange(
    process: subprocess.Popen[bytes], payload: bytes, timeout: float, limit: int
) -> bytes:
    """Exchange request/response without an unbounded pipe write or read."""
    assert process.stdin is not None and process.stdout is not None
    os.set_blocking(process.stdin.fileno(), False)
    os.set_blocking(process.stdout.fileno(), False)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    selector.register(process.stdin, selectors.EVENT_WRITE)
    deadline = time.monotonic() + timeout
    output = bytearray()
    sent = 0
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.wait()
                raise EvaluationSandboxError("protected evaluator timed out")
            events = selector.select(remaining)
            if not events:
                continue
            for key, _ in events:
                if key.fileobj is process.stdin:
                    try:
                        sent += os.write(process.stdin.fileno(), payload[sent : sent + 65536])
                    except BrokenPipeError:
                        sent = len(payload)
                    if sent == len(payload):
                        selector.unregister(process.stdin)
                        process.stdin.close()
                else:
                    chunk = os.read(
                        process.stdout.fileno(), min(8192, max(1, limit + 1 - len(output)))
                    )
                    if not chunk:
                        selector.unregister(process.stdout)
                        continue
                    output.extend(chunk)
                    if len(output) > limit:
                        process.kill()
                        process.wait()
                        raise EvaluationSandboxError(
                            "protected evaluator response exceeds size limit"
                        )
        remaining = max(0.0, deadline - time.monotonic())
        process.wait(timeout=remaining)
        return bytes(output)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise EvaluationSandboxError("protected evaluator timed out") from None
    finally:
        selector.close()


def _metric(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EvaluationSandboxError("protected evaluator returned an invalid metric")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise EvaluationSandboxError("protected evaluator returned an invalid metric")
    return result


def _force_remove_container(executable: str, container_name: str) -> None:
    try:
        completed = subprocess.run(  # noqa: S603 - fixed cleanup command
            [executable, "rm", "--force", "--ignore", container_name],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=False,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
    except (OSError, subprocess.SubprocessError):
        raise EvaluationSandboxUnavailable("protected evaluator cleanup failed") from None
    if completed.returncode != 0:
        raise EvaluationSandboxUnavailable("protected evaluator cleanup failed")


def _safe_name(value: str) -> bool:
    return isinstance(value, str) and bool(value) and all(c.isalnum() or c in "_-" for c in value)
