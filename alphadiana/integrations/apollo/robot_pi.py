"""General robot baselines: Diana's Pi drives a served Apollo robot episode.

Apollo owns the episode: case binding, the episode clock started before
environment initialization, and the native evidence. Its recipe selects the
``served`` external agent, so Apollo launches no agent and sends no prompt. Pi
runs here with Diana's own prompt, context policy and model, and reaches the
robot only through the generic MCP tools relayed from that served Environment.
Scoring reuses the verified Apollo native evidence of ``apollo_robotics``, so a
general baseline and an Apollo method are judged by the same reader.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness._native.process import run_native
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.registry import register_agent

from .robotics import (
    ApolloRoboticsAgent,
    ApolloRoboticsExecutionError,
    expected_episode,
    validate_config,
    verified_episode,
)

# The generic interface: observe, move both arms to absolute EEF targets with
# the gripper, read camera calibration, and stop. No VLA, perception or primitives.
GENERAL_ROBOT_TOOLS = (
    "view_env_state",
    "view_camera_meta",
    "inspect_image",
    "review_history",
    "control_arm",
    "finish",
)
# Both modes see the same robot tools; pi-coding also keeps Pi's coding tools.
MODES = {"llm-tools": (), "pi-coding": ("read", "bash", "edit", "write")}
_RELAY = "alphaapollo.reasoning.agents.external.bridge.served_relay"
_SESSION_DEFAULTS = {
    "max_calls": 2000,
    "call_timeout_s": 900,
    "startup_timeout_s": 120,
    "max_request_bytes": 65536,
    "max_result_bytes": 16 * 1024 * 1024,
    "image_history_messages": 4,
    "receipt_results": "digest",
}
_SESSION_OVERRIDES = frozenset(_SESSION_DEFAULTS)


def validate_robot_pi_config(config: dict) -> None:
    if not isinstance(config, dict):
        raise ValueError("apollo_robot_pi requires a mapping")
    allowed = {
        "python_executable",
        "config_paths",
        "timeout",
        "mode",
        "pi",
        "tool_session",
        "endpoint_timeout",
    }
    if set(config) - allowed or not {
        "python_executable",
        "config_paths",
        "timeout",
        "mode",
        "pi",
    } <= set(config):
        raise ValueError(
            "apollo_robot_pi requires python_executable, config_paths, timeout, mode and pi"
        )
    validate_config(
        {key: config[key] for key in ("python_executable", "config_paths", "timeout")}
    )
    if config["mode"] not in MODES:
        raise ValueError(f"mode must be one of {sorted(MODES)}")
    pi = config["pi"]
    if not isinstance(pi, dict) or {
        "tool_session",
        "disable_tools",
        "workspace_output_file",
    } & set(pi):
        raise ValueError(
            "pi settings may not declare tool_session, disable_tools or output files"
        )
    overrides = config.get("tool_session", {})
    if not isinstance(overrides, dict) or set(overrides) - _SESSION_OVERRIDES:
        raise ValueError(
            f"tool_session overrides must be among {sorted(_SESSION_OVERRIDES)}"
        )
    wait = config.get("endpoint_timeout", 1800)
    if type(wait) not in (int, float) or not 0 < wait < float("inf"):
        raise ValueError("endpoint_timeout must be a positive finite number of seconds")


def tool_session_settings(config: dict, served: Path) -> dict:
    """The task's MCP session: one relay to this served episode, nothing else."""

    return {
        **_SESSION_DEFAULTS,
        **config.get("tool_session", {}),
        "server": {
            "command": config["python_executable"],
            "args": [
                "-I",
                "-m",
                _RELAY,
                "--served-dir",
                str(served),
                "--tools",
                ",".join(GENERAL_ROBOT_TOOLS),
                "--wait-s",
                str(config.get("endpoint_timeout", 1800)),
            ],
        },
        "tool_ids": list(GENERAL_ROBOT_TOOLS),
        "native_tools": list(MODES[config["mode"]]),
    }


@register_agent("apollo_robot_pi")
class ApolloRobotPiAgent(ApolloRoboticsAgent):
    name = "apollo_robot_pi"
    benchmarks = {"robodojo"}

    @classmethod
    def validate_experiment_config(cls, config):
        errors = []
        try:
            validate_robot_pi_config(config.agent_config)
        except (TypeError, ValueError, OSError) as exc:
            errors.append(str(exc))
            return errors
        # Reuse every run-level rule of the Apollo agent route unchanged.
        proxy = copy.copy(config)
        proxy.agent_config = {
            key: config.agent_config[key]
            for key in ("python_executable", "config_paths", "timeout")
        }
        return errors + super().validate_experiment_config(proxy)

    def setup(self, config):
        validate_robot_pi_config(config)
        self.config = copy.deepcopy(config)
        # Validate Pi and its tool session once with a placeholder directory.
        self._pi_agent(Path("/served"), timeout=self.config["timeout"])

    def _pi_agent(self, served: Path, *, timeout: float):
        from alphadiana.harness.pi.agent import PiAgent

        # One Pi per task: concurrent tasks never share mutable Pi settings.
        agent = PiAgent()
        agent.setup(
            {
                **copy.deepcopy(self.config["pi"]),
                "tool_session": tool_session_settings(self.config, served),
                "timeout": timeout,
            }
        )
        return agent

    def solve(self, task, sandbox=None):
        from alphaapollo.reasoning.agents.external.agents.served import (
            DONE_FILE,
            SERVED_AGENT_DIR_ENV,
            SERVED_SCHEMA,
        )

        if sandbox is not None or task.attachments:
            raise ValueError("apollo_robot_pi accepts no extra sandbox or attachments")
        expected = expected_episode(task)
        if task.metadata.get("sample_index", 0) != 0:
            raise ValueError("apollo_robot_pi runs exactly one sample per native task")
        path = self.config["config_paths"].get(task.task_id)
        if path is None:
            raise ValueError("No frozen Apollo configuration for this Diana task")
        lifecycle = task.metadata.get("_lifecycle_path")
        execution_id = task.metadata.get("execution_id")
        if (
            not lifecycle
            or not isinstance(execution_id, str)
            or not execution_id.isalnum()
        ):
            raise ValueError("Run apollo_robot_pi through Diana Runner")
        artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        directory = artifact_root / self.name / execution_id
        directory.mkdir(parents=True, mode=0o700)
        served = directory / "served"
        served.mkdir(mode=0o700)
        root = directory / "execution"
        request = {
            "config_path": path,
            "config_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "expected": expected,
            "output_root": str(root),
        }
        request_path = directory / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        model = self.config["pi"].get("model", "")
        environment = dict(os.environ)
        environment["ALPHADIANA_PROCESS_INVOCATION"] = uuid.uuid4().hex
        environment[SERVED_AGENT_DIR_ENV] = str(served)
        # Apollo records which outside agent drove its served episode.
        environment["ALPHAAPOLLO_SERVED_MODEL_LABEL"] = (
            f"diana-pi:{self.config['mode']}:{model}"
        )
        response = AgentResponse(
            answer=None,
            metadata={
                "execution_mode": self.name,
                "apollo_execution_id": execution_id,
                "artifact_root": str(artifact_root),
                "process_invocation": environment["ALPHADIANA_PROCESS_INVOCATION"],
                "general_baseline": {"mode": self.config["mode"], "model": model},
            },
        )
        started = time.monotonic()
        worker: dict = {}

        def run_worker():
            try:
                run_native(
                    [
                        self.config["python_executable"],
                        "-I",
                        str(Path(__file__).with_name("robotics_worker.py")),
                        "--request",
                        str(request_path),
                    ],
                    cwd=directory,
                    env=environment,
                    log=directory / "worker.log",
                    timeout=self.config["timeout"],
                )
            except BaseException as exc:  # noqa: BLE001 - re-raised on the caller's thread
                worker["error"] = exc

        thread = threading.Thread(
            target=run_worker, name="apollo-served-worker", daemon=True
        )
        thread.start()
        pi_error = None
        try:
            try:
                endpoint = self._await_endpoint(served, thread, worker)
                pi_response = self._run_pi(task, endpoint, served)
                response.trajectory = pi_response.trajectory
                response.reasoning_trajectory = pi_response.reasoning_trajectory
                response.raw_output = pi_response.raw_output
                response.token_usage = pi_response.token_usage
                response.metadata["pi"] = {
                    "finish_reason": pi_response.finish_reason,
                    "wall_time_sec": pi_response.wall_time_sec,
                    "mcp_tool_session": pi_response.metadata.get("mcp_tool_session"),
                }
                report = {
                    "termination_reason": "timeout"
                    if pi_response.finish_reason == "timeout"
                    else "final",
                    "final_text": pi_response.answer
                    if isinstance(pi_response.answer, str)
                    else "",
                    "usage": json.loads(json.dumps(pi_response.token_usage or {})),
                }
            except _WorkerStopped:
                report = None
            except Exception as exc:  # noqa: BLE001 - the episode must still close
                pi_error = exc
                partial = getattr(exc, "partial_response", None)
                if partial is not None:
                    response.trajectory = partial.trajectory
                    response.metadata["pi"] = {
                        "finish_reason": partial.finish_reason,
                        "mcp_tool_session": partial.metadata.get("mcp_tool_session"),
                    }
                report = {"termination_reason": "external_error", "final_text": ""}
            if report is not None and not (served / DONE_FILE).exists():
                report.update(
                    schema=SERVED_SCHEMA,
                    agent={
                        "harness": "diana-pi",
                        "mode": self.config["mode"],
                        "model": model,
                    },
                )
                temporary = served / f".{DONE_FILE}.tmp"
                temporary.write_text(json.dumps(report), encoding="utf-8")
                os.replace(temporary, served / DONE_FILE)
            thread.join()
            if "error" in worker:
                raise worker["error"]
            if pi_error is not None:
                # A failed agent process is an infrastructure outcome, not a
                # measured task failure, even though the episode closed cleanly.
                raise RuntimeError(
                    f"Pi failed during the served episode: {pi_error}"
                ) from pi_error
            readback, digest = verified_episode(task, root, driver="agent")
            response.answer = readback.projection.correct
            response.finish_reason = readback.projection.terminal_reason
            response.response_json = {
                "run_manifest_digest": digest,
                "episode_id": readback.projection.episode_id,
            }
            return response
        except Exception as exc:
            response.finish_reason = type(exc).__name__
            error_type = (
                "timeout"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "agent_error"
            )
            raise ApolloRoboticsExecutionError(
                str(exc), response, error_type=error_type
            ) from exc
        finally:
            response.wall_time_sec = time.monotonic() - started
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

    def _await_endpoint(
        self, served: Path, thread: threading.Thread, worker: dict
    ) -> dict:
        from alphaapollo.reasoning.agents.external.agents.served import (
            ENDPOINT_FILE,
            SERVED_SCHEMA,
        )

        path = served / ENDPOINT_FILE
        deadline = time.monotonic() + self.config.get("endpoint_timeout", 1800)
        while not path.exists():
            if not thread.is_alive():
                raise _WorkerStopped()
            if time.monotonic() >= deadline:
                raise TimeoutError("Apollo did not publish the served episode in time")
            time.sleep(0.2)
        endpoint = json.loads(path.read_text(encoding="utf-8"))
        if endpoint.get("schema") != SERVED_SCHEMA:
            raise ValueError("served episode endpoint has an unsupported schema")
        if sorted(endpoint.get("tools", [])) != sorted(GENERAL_ROBOT_TOOLS):
            raise ValueError(
                "the Apollo recipe grants differ from the general robot interface"
            )
        if (
            not isinstance(endpoint.get("prompt"), str)
            or not endpoint["prompt"].strip()
        ):
            raise ValueError("served episode published no public instruction")
        return endpoint

    def _run_pi(self, task, endpoint: dict, served: Path) -> AgentResponse:
        from alphadiana.harness._native.evidence import redact_payload
        from alphadiana.harness.pi.tool_session import TaskToolSession

        # Pi sees only the Environment-authored public instruction; the Diana
        # task text names the task and layout group and is never forwarded.
        pi_task = BenchmarkTask(
            task_id=task.task_id,
            problem=endpoint["prompt"],
            ground_truth=None,
            metadata={
                key: task.metadata[key]
                for key in ("sample_index", "execution_id")
                if key in task.metadata
            },
        )
        remaining = max(1.0, endpoint["deadline_unix"] - time.time())
        # The served Environment's clock bounds Pi; a short grace lets Pi read
        # the terminal reply after the episode ends.
        pi = self._pi_agent(served, timeout=remaining + 60)
        session = TaskToolSession(
            pi.config["tool_session"],
            task_id=task.task_id,
            tool_ids=list(GENERAL_ROBOT_TOOLS),
            local=pi.config.get("runtime") == "process",
            remaining_timeout=remaining + 60,
        )
        started = time.monotonic()
        try:
            with session:
                pi_response = pi._solve(pi_task, tool_session=session, started=started)
            session.raise_if_failed(require_ready=True)
        except Exception as exc:
            partial = getattr(exc, "partial_response", AgentResponse(answer=None))
            partial.metadata["mcp_tool_session"] = session.receipt()
            exc.partial_response = partial
            raise
        pi_response.metadata["mcp_tool_session"] = session.receipt()
        pi_response.wall_time_sec = time.monotonic() - started
        return AgentResponse(
            **redact_payload(
                asdict(pi_response),
                credentials=session.credentials + (self.config["pi"].get("api_key"),),
            )
        )


class _WorkerStopped(Exception):
    """The Apollo worker exited before publishing its episode endpoint."""
