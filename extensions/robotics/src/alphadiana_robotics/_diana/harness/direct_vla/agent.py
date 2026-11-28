"""Run planner-free robotics episodes through Diana's existing Agent contract.

Each Diana task is one episode. The episodes of one benchmark task form a task
stream that runs in one worker process in the configured simulator interpreter,
as the official evaluator runs them. Runner owns scheduling and records; this
process imports no simulator, policy client, or numerical package.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.scorer.native_episode import validate_episode_result

if TYPE_CHECKING:
    from alphadiana.workflows.config.experiment_config import ExperimentConfig

_OPTIONS = {"python_executable", "policy", "timeout", "environment"}
_REQUIRED_POLICY_OPTIONS = {"host", "port", "checkpoint", "runtime_version"}
_POLICY_OPTIONS = _REQUIRED_POLICY_OPTIONS | {
    "expected_server_metadata",
    "infer_timeout_s",
}
_DEFAULT_TIMEOUT = 3600  # seconds per episode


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
    if timeout is not None and (
        type(timeout) not in (int, float) or not 0 < timeout < math.inf
    ):
        raise ValueError(
            "direct_vla.timeout must be a positive, finite number of seconds per episode or null"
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
    if "infer_timeout_s" in policy:
        deadline = policy["infer_timeout_s"]
        if type(deadline) not in (int, float) or not 0 < deadline < math.inf:
            raise ValueError(
                "direct_vla.policy.infer_timeout_s must be a positive finite number"
            )
    try:
        json.dumps(policy, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("direct_vla.policy must contain only JSON values") from exc


@dataclass
class _StreamRun:
    """One worker run covering every episode of a task stream."""

    identity: dict
    record_dir: Path
    artifact_root: Path
    result: dict
    failure: str
    next_index: int = 0  # The episode that solve() accepts next.


def _stream_identity(episode: dict) -> dict:
    return {key: value for key, value in episode.items() if key != "episode_index"}


@register_agent("direct_vla")
class DirectVLAAgent(Agent):
    """Run each task stream in an isolated worker and project each episode's evidence."""

    name = "direct_vla"
    version = "0.1"
    owns_task_runtime = True
    runtime_isolation_mode = "process"

    @classmethod
    def validate_experiment_config(cls, config: ExperimentConfig) -> list[str]:
        if "apollo_config" in config.agent_config:
            from alphadiana.harness.apollo.robotics.direct_vla import validate_config

            return validate_config(config)
        if config.benchmark_name in {"libero", "robodojo"}:
            return [
                f"direct_vla benchmark {config.benchmark_name} requires agent.config.apollo_config"
            ]
        errors: list[str] = []
        try:
            validate_runtime_config(config.agent_config)
        except ValueError as exc:
            errors.append(str(exc))
        if config.benchmark_name not in {"liberopro", "robocasa"}:
            errors.append("direct_vla requires benchmark liberopro or robocasa")
        # A stream's episodes run in order in one worker: these Runner options
        # would duplicate, reorder, retry, or resume episodes mid-stream.
        for name, expected in (
            ("num_samples", 1),
            ("max_concurrent", 1),
            ("task_retries", 0),
            ("redo_all", True),
        ):
            if getattr(config, name) != expected:
                errors.append(f"direct_vla task streams require {name}={expected}")
        return errors

    def setup(self, config: dict) -> None:
        self._apollo = None
        if "apollo_config" in config:
            from alphadiana.harness.apollo.robotics.direct_vla import ApolloDirectVLA

            self._apollo = ApolloDirectVLA(config)
            return
        validate_runtime_config(config)
        self.config = dict(config)
        self._stream: _StreamRun | None = None

    def prepare_tasks(self, tasks, *, concurrency, cancelled):
        """Bind one complete plan when Apollo owns the parallel worker lifetime."""
        if self._apollo is not None:
            self._apollo.prepare(tasks, concurrency=concurrency, cancelled=cancelled)
            return True
        return False

    def teardown(self) -> None:
        self._apollo = None
        self._stream = None

    def solve(self, task: BenchmarkTask, sandbox: Any = None) -> AgentResponse:
        """Run the stream at its first episode; later episodes read its records."""
        if self._apollo is not None:
            return self._apollo.solve(task, sandbox)
        if sandbox is not None:
            raise ValueError("direct_vla owns its simulator process; omit sandbox")
        episode = task.metadata.get("robotics")
        if not isinstance(episode, dict):
            raise ValueError("direct_vla requires a liberopro or robocasa task")
        # Runner validation enforces one in-order sample; refuse paths that skip it.
        if task.metadata.get("sample_index", 0) != 0:
            raise ValueError("direct_vla runs one sample of each episode")
        identity, index = _stream_identity(episode), episode["episode_index"]
        if index == 0:
            self._stream = self._run_stream(task, identity)
        elif (
            self._stream is None
            or self._stream.identity != identity
            or self._stream.next_index != index
        ):
            raise ValueError(
                "direct_vla must receive each task stream's episodes in order from episode 0"
            )
        self._stream.next_index = index + 1
        return self._episode_response(task, self._stream, index)

    def _run_stream(self, task: BenchmarkTask, identity: dict) -> _StreamRun:
        record_dir, artifact_root = self._record_dir(task)
        request_path = record_dir / "request.json"
        request = {
            "stream": identity,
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
            str(record_dir / "stream.json"),
        ]
        process_error = None
        timeout = self.config.get("timeout", _DEFAULT_TIMEOUT)
        try:
            run_native(
                command,
                cwd=record_dir,
                env={**os.environ, **self.config.get("environment", {})},
                log=record_dir / "worker.log",
                timeout=None
                if timeout is None
                else timeout * identity["episode_count"],
            )
        except subprocess.TimeoutExpired:
            process_error = "Direct VLA stream deadline exceeded"
        except (OSError, RuntimeError) as exc:
            process_error = f"Direct VLA worker failed: {exc}"
        try:
            result = json.loads(
                (record_dir / "stream.json").read_text(encoding="utf-8")
            )
            if not isinstance(result, dict):
                raise ValueError("stream result must be an object")
        except (OSError, ValueError) as exc:
            result = {"error": f"cannot read the stream result: {exc}"}
        failure = "; ".join(filter(None, (process_error, result.get("error"))))
        if not failure and result.get("completed") is not True:
            failure = "Direct VLA stream did not complete"
        return _StreamRun(identity, record_dir, artifact_root, result, failure)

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
    def _episode_response(
        task: BenchmarkTask, stream: _StreamRun, index: int
    ) -> AgentResponse:
        """Project one episode; every episode of an incomplete stream stays unscored.

        Streams cannot resume mid-way, so a partial stream has no scoring value:
        it must be rerun from episode 0. Its evidence is still retained. In a
        complete stream, an invalid episode stays unscored on its own.
        """
        episodes = stream.result.get("episodes")
        if (
            isinstance(episodes, list)
            and index < len(episodes)
            and isinstance(episodes[index], dict)
        ):
            result = dict(episodes[index])
        else:
            result = {
                "completed": False,
                "success": None,
                "error": "episode did not run",
            }
        response = AgentResponse(
            answer=result.get("success"),
            response_json=result,
            wall_time_sec=result.get("elapsed_seconds", 0.0),
            finish_reason=result.get("stop_reason", "runtime_error"),
            metadata={
                "execution_mode": "direct_vla",
                "benchmark": task.metadata["robotics"]["benchmark"],
            },
            artifact_manifest={"files": _evidence_files(stream, index)},
        )
        failure = stream.failure
        if not failure:
            try:
                validate_episode_result(task, response)
            except (TypeError, ValueError) as exc:
                failure = f"Invalid native episode result: {exc}"
                if result.get("error"):
                    failure += f"; {result['error']}"
        if failure:
            # The worker's own claims are untrusted once the host saw a failure.
            response.answer = None
            response.finish_reason = "runtime_error"
            response.response_json.update(
                completed=False, success=None, host_error=failure
            )
            raise DirectVLAExecutionError(failure, response)
        return response


def _evidence_files(stream: _StreamRun, index: int) -> dict[str, str]:
    """Stream-level files plus this episode's own directory, relative to the run."""
    paths = [path for path in stream.record_dir.iterdir() if path.is_file()]
    episode_dir = stream.record_dir / f"episode-{index:03d}"
    if episode_dir.is_dir():
        paths += [path for path in episode_dir.rglob("*") if path.is_file()]
    files: dict[str, str] = {}
    for path in sorted(paths):
        if path.is_symlink() or not path.resolve().is_relative_to(
            stream.record_dir.resolve()
        ):
            raise ValueError("Native evidence escapes its stream directory")
        name = "native_" + path.relative_to(stream.record_dir).as_posix()
        files[name] = path.relative_to(stream.artifact_root).as_posix()
    return files
