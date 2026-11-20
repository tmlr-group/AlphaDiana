"""General robot baselines: Diana's Pi drives a served Apollo robot episode.

Apollo owns the episode: case binding, the episode clock started before
environment initialization, and the native evidence. Its recipe selects the
``served`` external agent, so Apollo launches no agent and sends no prompt. Pi
runs here with Diana's own prompt, context policy and model, and reaches the
robot only through the generic MCP tools relayed from that served Environment.
Everything else (GPU slots, infrastructure-invalid outcomes, attempts, the
reporting gate and scoring) is the ``apollo_robotics`` route unchanged, so a
general baseline and an Apollo method are run and judged the same way.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.registry import register_agent

from .robotics import ApolloRoboticsAgent, validate_config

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
# Identical for every mode and model: it names no task, tool strategy or domain skill.
DEFAULT_SYSTEM_PROMPT = (
    "You control a dual-arm robot in a simulator through the provided robot tools. "
    "Complete the task in the user message. Observe the scene and the robot state "
    "with the tools, move the arms with control_arm, and check the result of each "
    "action before choosing the next one. The environment decides success. Call "
    "finish when the task is done or you cannot make further progress."
)
_RELAY = "alphaapollo.reasoning.agents.external.bridge.served_relay"
# Pi's model entry must accept the camera images the robot tools return.
IMAGE_INPUT = ["text", "image"]
_SESSION_DEFAULTS = {
    "max_calls": 2000,
    "call_timeout_s": 900,
    "startup_timeout_s": 120,
    "max_request_bytes": 65536,
    "max_result_bytes": 16 * 1024 * 1024,
    "image_history_messages": 4,
    "receipt_results": "digest",
    # A turn without a tool call before the episode ends gets a neutral
    # continue message, up to this many times in a row (see tool_session).
    "continue_nudges": 5,
}
_OWN_OPTIONS = frozenset({"mode", "pi", "tool_session", "endpoint_timeout"})
# Pi may read the served terminal reply briefly after the episode clock ends.
_PI_GRACE_S = 60


def apollo_options(config: dict) -> dict:
    """The options this agent shares with ``apollo_robotics``."""
    return {key: value for key, value in config.items() if key not in _OWN_OPTIONS}


def validate_robot_pi_config(config: dict) -> None:
    if not isinstance(config, dict) or not {"mode", "pi"} <= set(config):
        raise ValueError(
            "apollo_robot_pi requires mode and pi besides the Apollo options"
        )
    validate_config(apollo_options(config), allow_unbounded=True)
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
    if "image" not in pi.get("input_modalities", IMAGE_INPUT):
        # Every observation is camera images; a text-only model entry makes Pi
        # drop them silently, which is not the baseline being measured.
        raise ValueError(
            "the general robot baselines send camera images; pi.input_modalities "
            "must include 'image' (default ['text', 'image'])"
        )
    overrides = config.get("tool_session", {})
    if not isinstance(overrides, dict) or set(overrides) - set(_SESSION_DEFAULTS):
        raise ValueError(
            f"tool_session overrides must be among {sorted(_SESSION_DEFAULTS)}"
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


class _ServedEpisodeError(RuntimeError):
    """The outside agent, not Apollo, ended the served episode abnormally."""

    def __init__(self, message: str, infra_reason: str):
        super().__init__(message)
        self.infra_reason = infra_reason


def _stop_pi(pi) -> None:
    """Stop one task's Pi in either runtime; never raise from a worker thread."""
    try:
        if pi.config.get("runtime") == "process":
            from alphadiana.harness._native.process import cleanup_execution

            cleanup_execution(pi.execution_id, pi.config["process_root"])
        else:
            from alphadiana.harness._native.invocation import cleanup_execution

            cleanup_execution(pi.execution_id, pi.runtime)
    except Exception:  # noqa: BLE001 - the episode's own outcome is reported
        pass


class _WorkerStopped(Exception):
    """The Apollo worker exited before publishing its episode endpoint."""


@register_agent("apollo_robot_pi")
class ApolloRobotPiAgent(ApolloRoboticsAgent):
    name = "apollo_robot_pi"
    version = "general-baseline.v1"
    benchmarks = {"robodojo"}

    @classmethod
    def validate_experiment_config(cls, config):
        try:
            validate_robot_pi_config(config.agent_config)
        except (TypeError, ValueError, OSError) as exc:
            return [str(exc)]
        # Every run-level rule of the Apollo agent route applies unchanged.
        proxy = copy.copy(config)
        proxy.agent_config = apollo_options(config.agent_config)
        return super().validate_experiment_config(proxy)

    def setup(self, config):
        from alphadiana.harness.pi.version import pinned_pi_version, require_pinned_pi

        validate_robot_pi_config(config)
        pi = config["pi"]
        # Both modes run Diana's pinned Pi: the image is built from it, and a
        # host-process Pi must report exactly that version before any episode.
        process = pi.get("runtime") == "process"
        self.pi_identity = {
            "runtime": "process" if process else "podman",
            "version": require_pinned_pi(pi["pi_bin"])
            if process
            else pinned_pi_version(),
            **({} if process else {"image": pi.get("image")}),
        }
        super().setup(apollo_options(config))
        self.config.update(
            {key: copy.deepcopy(config[key]) for key in _OWN_OPTIONS & set(config)}
        )
        # Validate Pi and its tool session once with a placeholder directory.
        self._pi_agent(Path("/served"), timeout=6000 + _PI_GRACE_S)

    def _pi_agent(self, served: Path, *, timeout: float):
        from alphadiana.harness.pi.agent import PiAgent

        # One Pi per task: concurrent episodes never share mutable Pi settings.
        agent = PiAgent()
        agent.setup(
            {
                "input_modalities": list(IMAGE_INPUT),
                **copy.deepcopy(self.config["pi"]),
                "tool_session": tool_session_settings(self.config, served),
                "timeout": timeout,
            }
        )
        return agent

    def _run_worker(
        self,
        argv,
        *,
        directory,
        environment,
        response,
        on_start=None,
        on_terminate=None,
    ):
        from alphaapollo.reasoning.agents.external.agents.served import (
            DONE_FILE,
            SERVED_AGENT_DIR_ENV,
            SERVED_SCHEMA,
        )

        served = directory / "served"
        served.mkdir(mode=0o700)
        model = self.config["pi"].get("model", "")
        environment[SERVED_AGENT_DIR_ENV] = str(served)
        # Apollo records which outside agent drove its served episode.
        environment["ALPHAAPOLLO_SERVED_MODEL_LABEL"] = (
            f"diana-pi:{self.config['mode']}:{model}"
        )
        response.metadata["general_baseline"] = {
            "mode": self.config["mode"],
            "model": model,
            "pi": dict(self.pi_identity),
        }
        worker: dict = {}
        # The running Pi of this episode, so the worker's end can stop it too.
        agent: dict = {"pi": None, "done": False, "stopped": False}
        lock = threading.Lock()

        def run():
            try:
                # The runner's SIGTERM handler and Diana's deadline reach the
                # worker through these hooks, exactly as for apollo_robotics.
                super(ApolloRobotPiAgent, self)._run_worker(
                    argv,
                    directory=directory,
                    environment=environment,
                    response=response,
                    on_start=on_start,
                    on_terminate=on_terminate,
                )
            except BaseException as exc:  # noqa: BLE001 - re-raised on the caller's thread
                worker["error"] = exc
            finally:
                # Whatever ended the worker (runner signal, deadline, crash or
                # a finished episode), Pi must not outlive its episode.
                with lock:
                    pi = agent["pi"]
                    agent["stopped"] = pi is not None and not agent["done"]
                if agent["stopped"]:
                    _stop_pi(pi)

        thread = threading.Thread(target=run, name="apollo-served-worker", daemon=True)
        thread.start()
        failure = None
        report = None
        try:
            endpoint = self._await_endpoint(served, thread)
            pi_response = self._run_pi(endpoint, served, response, agent, lock, thread)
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
            pass  # the worker's own error explains the missing endpoint
        except _ServedEpisodeError as exc:
            failure = exc
            report = {"termination_reason": "external_error", "final_text": ""}
        except Exception as exc:  # noqa: BLE001 - the served episode must still close
            failure = _ServedEpisodeError(
                f"Pi failed during the served episode: {exc}", "agent_failed"
            )
            failure.__cause__ = exc
            report = {"termination_reason": "external_error", "final_text": ""}
        finally:
            with lock:
                agent["done"] = True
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
        if failure is not None and agent["stopped"]:
            # The episode ended first and its native evidence decides; Pi was
            # only stopped because it outlived that episode.
            response.metadata.setdefault("pi", {})["stopped_after_episode"] = True
            failure = None
        if failure is not None:
            # A failed outside agent is an infrastructure outcome, not a measured
            # task failure, even though Apollo closed the episode cleanly.
            raise failure

    def _await_endpoint(self, served: Path, thread: threading.Thread) -> dict:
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
                raise _ServedEpisodeError(
                    "Apollo did not publish the served episode in time",
                    "endpoint_timeout",
                )
            time.sleep(0.2)
        endpoint = json.loads(path.read_text(encoding="utf-8"))
        if endpoint.get("schema") != SERVED_SCHEMA:
            raise _ServedEpisodeError(
                "served endpoint has an unsupported schema", "served_interface"
            )
        if sorted(endpoint.get("tools", [])) != sorted(GENERAL_ROBOT_TOOLS):
            raise _ServedEpisodeError(
                "the Apollo recipe grants differ from the general robot interface",
                "served_interface",
            )
        if (
            not isinstance(endpoint.get("prompt"), str)
            or not endpoint["prompt"].strip()
        ):
            raise _ServedEpisodeError(
                "served episode published no public instruction", "served_interface"
            )
        return endpoint

    def _run_pi(
        self,
        endpoint: dict,
        served: Path,
        response: AgentResponse,
        agent: dict,
        lock: threading.Lock,
        worker: threading.Thread,
    ) -> AgentResponse:
        from alphadiana.harness._native.evidence import redact_payload
        from alphadiana.harness.pi.tool_session import TaskToolSession

        # Pi sees only the Environment-authored public instruction; the Diana
        # task text names the task and layout group and is never forwarded.
        task_id = endpoint.get("task_id") or "served-episode"
        pi_task = BenchmarkTask(
            task_id=task_id, problem=endpoint["prompt"], ground_truth=None
        )
        # The served Environment's clock bounds Pi, not Diana's process backstop.
        remaining = max(1.0, endpoint["deadline_unix"] - time.time()) + _PI_GRACE_S
        pi = self._pi_agent(served, timeout=remaining)
        with lock:
            if not worker.is_alive():
                raise _WorkerStopped()  # the episode ended before Pi could start
            agent["pi"] = pi
        session = TaskToolSession(
            pi.config["tool_session"],
            task_id=task_id,
            tool_ids=list(GENERAL_ROBOT_TOOLS),
            local=pi.config.get("runtime") == "process",
            remaining_timeout=remaining,
        )
        credentials = session.credentials + (self.config["pi"].get("api_key"),)
        started = time.monotonic()
        try:
            with session:
                try:
                    pi_response = pi._solve(
                        pi_task, tool_session=session, started=started
                    )
                except ValueError as exc:
                    if "Missing final assistant response" not in str(exc):
                        raise
                    # Pi ended on an empty reply (for example after finish, or
                    # after the continue nudges). That is an agent stop; the
                    # served episode's native evidence decides the outcome.
                    pi_response = AgentResponse(
                        answer="",
                        finish_reason="stop",
                        response_json={"model_input": pi.config["input_modalities"]},
                        metadata={"final_response_missing": True},
                    )
            session.raise_if_failed(require_ready=True)
        except Exception as exc:
            partial = getattr(exc, "partial_response", None) or AgentResponse(
                answer=None
            )
            response.trajectory = redact_payload(
                partial.trajectory, credentials=credentials
            )
            response.metadata["pi"] = redact_payload(
                {
                    "finish_reason": partial.finish_reason,
                    "mcp_tool_session": session.receipt(),
                },
                credentials=credentials,
            )
            raise
        pi_response.metadata["mcp_tool_session"] = session.receipt()
        pi_response.wall_time_sec = time.monotonic() - started
        model_input = (pi_response.response_json or {}).get("model_input")
        if not isinstance(model_input, list) or "image" not in model_input:
            # An older Pi bridge (for example a stale Podman image) ignores
            # input_modalities; its text-only run must not become a score.
            raise _ServedEpisodeError(
                f"Pi's model entry accepted {model_input!r}, not camera images; "
                "rebuild the Pi image from this Diana revision",
                "agent_model_text_only",
            )
        pi_response = AgentResponse(
            **redact_payload(asdict(pi_response), credentials=credentials)
        )
        response.trajectory = pi_response.trajectory
        response.reasoning_trajectory = pi_response.reasoning_trajectory
        response.raw_output = pi_response.raw_output
        receipt = pi_response.metadata.get("mcp_tool_session") or {}
        response.metadata["pi"] = {
            "continue_nudges": len(receipt.get("continue_nudges", [])),
            "finish_reason": pi_response.finish_reason,
            "wall_time_sec": pi_response.wall_time_sec,
            "token_usage": pi_response.token_usage,
            "mcp_tool_session": pi_response.metadata.get("mcp_tool_session"),
        }
        return pi_response
