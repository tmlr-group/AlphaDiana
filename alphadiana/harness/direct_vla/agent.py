"""Run a planner-free robotics episode through Diana's existing Agent contract.

Each task runs one fresh worker process in the configured simulator interpreter.
Runner owns scheduling and records; this process imports no simulator, policy
client, or numerical package.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.engine.components import register_agent
from alphadiana.harness._internal.native_process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.scorer.native_episode import validate_episode_result

if TYPE_CHECKING:
    from alphadiana.engine.config.experiment_config import ExperimentConfig

_OPTIONS = {"python_executable", "policy", "timeout", "environment"}
_REQUIRED_POLICY_OPTIONS = {"host", "port", "checkpoint", "runtime_version"}
_POLICY_OPTIONS = _REQUIRED_POLICY_OPTIONS | {"expected_server_metadata"}
_DEFAULT_TIMEOUT = 3600


class DirectVLAExecutionError(RuntimeError):
    """Keep partial native evidence available to Runner after an execution failure."""

    def __init__(self, message: str, response: AgentResponse) -> None:
        super().__init__(message)
        self.partial_response = response


def validate_runtime_config(config: dict) -> None:
    """Reject an unusable configuration before any worker starts."""
    if not isinstance(config, dict):
        raise ValueError("direct_vla config must be a mapping")
    unknown = set(config) - _OPTIONS
    if unknown:
        raise ValueError(f"Unknown direct_vla options: {sorted(unknown)}")
    executable = config.get("python_executable")
    if (
        not isinstance(executable, str)
        or not os.path.isabs(executable)
        or not os.path.isfile(executable)
        or not os.access(executable, os.X_OK)
    ):
        raise ValueError(
            "direct_vla.python_executable must be an absolute path to an executable"
        )
    timeout = config.get("timeout", _DEFAULT_TIMEOUT)
    if type(timeout) not in (int, float) or not 0 < timeout < math.inf:
        raise ValueError(
            "direct_vla.timeout must be a positive, finite number of seconds"
        )
    environment = config.get("environment", {})
    if not isinstance(environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in environment.items()
    ):
        raise ValueError("direct_vla.environment must map variable names to strings")
    policy = config.get("policy")
    if not isinstance(policy, dict):
        raise ValueError("direct_vla.policy must be a mapping")
    missing = _REQUIRED_POLICY_OPTIONS - set(policy)
    unknown = set(policy) - _POLICY_OPTIONS
    if missing or unknown:
        raise ValueError(
            f"direct_vla.policy is missing {sorted(missing)} or has unknown {sorted(unknown)}"
        )
    for key in ("host", "checkpoint", "runtime_version"):
        if not isinstance(policy[key], str) or not policy[key].strip():
            raise ValueError(f"direct_vla.policy.{key} must be a nonempty string")
    if type(policy["port"]) is not int or not 0 < policy["port"] < 65536:
        raise ValueError("direct_vla.policy.port must be an integer in 1..65535")
    if not isinstance(policy.get("expected_server_metadata", {}), dict):
        raise ValueError("direct_vla.policy.expected_server_metadata must be a mapping")
    try:
        json.dumps(policy, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("direct_vla.policy must contain only JSON values") from exc


@register_agent("direct_vla")
class DirectVLAAgent(Agent):
    """Run one isolated simulator worker and project its evidence into a response."""

    name = "direct_vla"
    version = "0.1"
    owns_task_runtime = True
    runtime_isolation_mode = "process"

    @classmethod
    def validate_experiment_config(cls, config: ExperimentConfig) -> list[str]:
        errors: list[str] = []
        try:
            validate_runtime_config(config.agent_config)
        except ValueError as exc:
            errors.append(str(exc))
        if config.benchmark_name not in {"liberopro", "robocasa"}:
            errors.append("direct_vla requires benchmark liberopro or robocasa")
        # One fresh first episode per task: these Runner options would either
        # duplicate that episode or resume it mid-stream.
        for name, expected in (
            ("num_samples", 1),
            ("max_concurrent", 1),
            ("task_retries", 0),
            ("redo_all", True),
        ):
            if getattr(config, name) != expected:
                errors.append(
                    f"direct_vla first-episode runs require {name}={expected}"
                )
        return errors

    def setup(self, config: dict) -> None:
        validate_runtime_config(config)
        self.config = dict(config)

    def solve(self, task: BenchmarkTask, sandbox: Any = None) -> AgentResponse:
        if sandbox is not None:
            raise ValueError("direct_vla owns its simulator process; omit sandbox")
        if not isinstance(task.metadata.get("robotics"), dict):
            raise ValueError("direct_vla requires a liberopro or robocasa task")
        record_dir, artifact_root = self._record_dir(task)
        request_path = record_dir / "request.json"
        request = {
            "task_id": task.task_id,
            "episode": task.metadata["robotics"],
            "policy": self.config["policy"],
            "record_dir": str(record_dir),
        }
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        command = [
            self.config["python_executable"],
            str(Path(__file__).with_name("worker.py")),
            "--request",
            str(request_path),
            "--output",
            str(record_dir / "episode.json"),
        ]
        started = time.monotonic()
        failure = None
        try:
            run_native(
                command,
                cwd=record_dir,
                env={**os.environ, **self.config.get("environment", {})},
                log=record_dir / "worker.log",
                timeout=self.config.get("timeout", _DEFAULT_TIMEOUT),
            )
        except subprocess.TimeoutExpired:
            failure = "Direct VLA episode deadline exceeded; outcome is incomplete"
        except (OSError, RuntimeError) as exc:
            failure = f"Direct VLA worker failed: {exc}"
        response = self._read_response(
            task, record_dir, artifact_root, time.monotonic() - started
        )
        if failure is None:
            try:
                validate_episode_result(task, response)
            except (TypeError, ValueError) as exc:
                failure = f"Invalid native episode result: {exc}"
        if failure is not None:
            # The worker's own claims are untrusted once the host saw a failure.
            response.answer = None
            response.finish_reason = "runtime_error"
            response.response_json.update(
                completed=False, success=None, host_error=failure
            )
            raise DirectVLAExecutionError(failure, response)
        return response

    @staticmethod
    def _record_dir(task: BenchmarkTask) -> tuple[Path, Path]:
        """Place native evidence where ResultStore archives run artifacts."""
        lifecycle = task.metadata.get("_lifecycle_path")
        execution_id = task.metadata.get("execution_id")
        if (
            not lifecycle
            or not isinstance(execution_id, str)
            or not execution_id.isalnum()
        ):
            raise ValueError(
                "Run direct_vla through Diana Runner to bind its artifact directory"
            )
        # Runner writes <run>/lifecycle/<task>.jsonl; artifacts live in <run>/artifacts.
        artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        record_dir = artifact_root / "direct_vla" / execution_id
        record_dir.mkdir(parents=True)
        return record_dir, artifact_root

    @staticmethod
    def _read_response(
        task: BenchmarkTask, record_dir: Path, artifact_root: Path, elapsed: float
    ) -> AgentResponse:
        """Read the worker result and list every file it left as evidence."""
        try:
            result = json.loads(
                (record_dir / "episode.json").read_text(encoding="utf-8")
            )
            if not isinstance(result, dict):
                raise ValueError("episode result must be an object")
        except (OSError, ValueError) as exc:
            result = {"completed": False, "success": None, "error": str(exc)}
        files: dict[str, str] = {}
        for path in sorted(record_dir.rglob("*")):
            if path.is_file():
                if path.is_symlink() or not path.resolve().is_relative_to(
                    record_dir.resolve()
                ):
                    raise ValueError("Native evidence escapes its episode directory")
                name = "native_" + path.relative_to(record_dir).as_posix()
                files[name] = path.relative_to(artifact_root).as_posix()
        return AgentResponse(
            answer=result.get("success"),
            response_json=result,
            wall_time_sec=elapsed,
            finish_reason=result.get("stop_reason", "runtime_error"),
            metadata={
                "execution_mode": "direct_vla",
                "benchmark": task.metadata["robotics"]["benchmark"],
            },
            artifact_manifest={"files": files},
        )
