"""Adapt a planner-free robotics episode to Diana's existing execution contract.

The worker owns one fresh simulator episode. Runner owns scheduling and records;
no simulator, policy client, or numerical package is imported in this process.
"""

from __future__ import annotations

import json
import math
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.engine.components import register_agent
from alphadiana.harness.base import Agent, AgentResponse

if TYPE_CHECKING:
    from alphadiana.engine.config.experiment_config import ExperimentConfig


class DirectVLAExecutionError(RuntimeError):
    """Keep partial native evidence available to Runner after an execution failure."""

    def __init__(self, message: str, response: AgentResponse) -> None:
        super().__init__(message)
        self.partial_response = response


def validate_runtime_config(config: dict) -> None:
    """Check the host configuration before acquiring a simulator process."""
    if not isinstance(config, dict):
        raise ValueError("direct_vla config must be a mapping")
    allowed = {"python_executable", "policy", "episode_timeout_sec", "environment"}
    unknown = set(config) - allowed
    if unknown:
        raise ValueError(f"Unknown direct_vla options: {sorted(unknown)}")
    executable = config.get("python_executable")
    if not isinstance(executable, str) or not Path(executable).is_absolute():
        raise ValueError("direct_vla.python_executable must be an absolute path")
    if not Path(executable).is_file() or not os.access(executable, os.X_OK):
        raise ValueError("direct_vla.python_executable must be an executable file")
    timeout = config.get("episode_timeout_sec", 3600)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("direct_vla.episode_timeout_sec must be positive and finite")
    environment = config.get("environment", {})
    if not isinstance(environment, dict) or any(
        not isinstance(key, str)
        or not key
        or not isinstance(value, str)
        or "=" in key
        or "\0" in key + value
        for key, value in environment.items()
    ):
        raise ValueError("direct_vla.environment must contain valid string assignments")
    policy = config.get("policy")
    if not isinstance(policy, dict):
        raise ValueError("direct_vla.policy must be a mapping")
    required = {"host", "port", "checkpoint", "runtime_version"}
    optional = {"replan_steps", "expected_server_metadata"}
    if required - set(policy) or set(policy) - required - optional:
        raise ValueError(
            "policy requires host, port, checkpoint, runtime_version; "
            "optional: replan_steps, expected_server_metadata"
        )
    for key in ("host", "checkpoint", "runtime_version"):
        if not isinstance(policy[key], str) or not policy[key].strip():
            raise ValueError(f"policy.{key} must be a nonempty string")
    if type(policy["port"]) is not int or not 1 <= policy["port"] <= 65535:
        raise ValueError("policy.port must be an integer in 1..65535")
    replan_steps = policy.get("replan_steps", 5)
    if type(replan_steps) is not int or replan_steps != 5:
        raise ValueError("The initial direct_vla profiles require replan_steps=5")
    if not isinstance(policy.get("expected_server_metadata", {}), dict):
        raise ValueError("policy.expected_server_metadata must be a mapping")
    try:
        json.dumps(policy, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("policy must contain finite JSON-compatible values") from exc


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
        for name, expected in (
            ("num_samples", 1),
            ("max_concurrent", 1),
            ("task_retries", 0),
            ("redo_all", True),
        ):
            if getattr(config, name) != expected:
                errors.append(
                    f"direct_vla first-episode validation requires {name}={expected}"
                )
        return errors

    def setup(self, config: dict) -> None:
        validate_runtime_config(config)
        if os.name != "posix":
            raise ValueError("direct_vla process-group cleanup requires POSIX")
        self.config = dict(config)
        self.config["policy"] = {"replan_steps": 5, **config["policy"]}

    def solve(self, task: BenchmarkTask, sandbox: Any = None) -> AgentResponse:
        if sandbox is not None:
            raise ValueError("direct_vla owns its simulator process; omit sandbox")
        episode = task.metadata.get("robotics")
        if not isinstance(episode, dict) or episode.get("episode_index") != 0:
            raise ValueError(
                "direct_vla requires an explicit first-episode robotics task"
            )
        if task.metadata.get("sample_index", 0) != 0:
            raise ValueError(
                "direct_vla does not map sample indexes to simulator rollouts"
            )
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
        # Runner supplies this task-local path before solve; use its run directory
        # so ResultStore can archive native binary sidecars in its existing namespace.
        artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        record_dir = artifact_root / "direct_vla" / execution_id
        record_dir.mkdir(parents=True, exist_ok=False)
        request_path = record_dir / "request.json"
        output_path = record_dir / "episode.json"
        request_path.write_text(
            json.dumps(
                {
                    "task_id": task.task_id,
                    "episode": episode,
                    "policy": self.config["policy"],
                    "record_dir": str(record_dir),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        command = [
            self.config["python_executable"],
            str(Path(__file__).with_name("worker.py")),
            "--request",
            str(request_path),
            "--output",
            str(output_path),
        ]
        environment = {**os.environ, **self.config.get("environment", {})}
        start = time.monotonic()
        failure = None
        with (record_dir / "worker.log").open("wb") as log:
            try:
                process = subprocess.Popen(
                    command,
                    stdout=log,
                    stderr=log,
                    env=environment,
                    start_new_session=True,
                )
            except OSError as exc:
                response = self._read_response(
                    task,
                    output_path,
                    record_dir,
                    artifact_root,
                    time.monotonic() - start,
                )
                raise DirectVLAExecutionError(
                    f"Cannot start Direct VLA worker: {exc}", response
                ) from exc
            try:
                returncode = process.wait(
                    timeout=self.config.get("episode_timeout_sec", 3600)
                )
                if returncode:
                    failure = f"Direct VLA worker exited with status {returncode}"
            except subprocess.TimeoutExpired:
                failure = "Direct VLA episode deadline exceeded; outcome is incomplete"
            finally:
                # Descendants can outlive a successful or failed leader.
                try:
                    self._stop_worker(process)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    cleanup_error = f"Direct VLA worker cleanup failed: {exc}"
                    failure = "; ".join(filter(None, (failure, cleanup_error)))
        response = self._read_response(
            task, output_path, record_dir, artifact_root, time.monotonic() - start
        )
        if failure:
            response.answer = None
            response.finish_reason = "runtime_error"
            response.response_json["completed"] = False
            response.response_json["success"] = None
            response.response_json["process_error"] = failure
            raise DirectVLAExecutionError(failure, response)
        try:
            from alphadiana.scorer.native_episode import validate_episode_result

            validate_episode_result(task, response)
        except (ValueError, TypeError) as exc:
            response.answer = None
            response.finish_reason = "runtime_error"
            raise DirectVLAExecutionError(
                f"Invalid native episode result: {exc}", response
            ) from exc
        return response

    @staticmethod
    def _stop_worker(process: subprocess.Popen) -> None:
        """Reclaim the owned process group even when its leader has exited."""
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        finally:
            # A reaped leader does not prove its descendants honored SIGTERM.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=3)

    @staticmethod
    def _read_response(
        task: BenchmarkTask,
        output_path: Path,
        record_dir: Path,
        artifact_root: Path,
        elapsed: float,
    ) -> AgentResponse:
        """Read the outcome and retain every native sidecar, including partial runs."""
        try:
            result = json.loads(output_path.read_text(encoding="utf-8"))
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
