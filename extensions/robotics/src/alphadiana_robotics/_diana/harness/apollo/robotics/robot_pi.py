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
from alphadiana.harness._native.invocation import NativeHarnessError
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.registry import register_agent

from .agent import ApolloRoboticsAgent
from .config import validate_config
from .gate import AGENT_EPISODE_CLOCK_S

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
# A transient 429/5xx or dropped connection must not end a baseline episode:
# Pi retries the turn after 5, 10 and 20 s (each delay capped at 30 s). The
# served episode's clock still bounds everything; Pi is stopped with it.
TRANSIENT_RETRY = {"max_retries": 3, "base_delay_s": 5, "max_delay_s": 30}

# AlphaApollo docs/domains/shared_setting.md, the protocol for every method and
# baseline: 131,072-token client context, output budget from the remaining
# context, compaction 16384/20000, reasoning medium, temperature 1, top_p 0.95,
# generation seed 0.
SHARED_SETTING = {
    "context_window": 131072,
    "reasoning": "medium",
    "compaction": {
        "enabled": True,
        "reserve_tokens": 16384,
        "keep_recent_tokens": 20000,
    },
    "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
}
# vllm: an endpoint with vLLM's /tokenize (the Qwen gateways). Each request's
# output budget is the context left after its tokenized prompt.
# api: a hosted OpenAI-compatible provider without /tokenize. Its output cap is
# the explicit pi.max_tokens (the largest the provider accepts), and only the
# sampling fields the provider supports are sent.
ENDPOINTS = ("vllm", "api")
# A vllm-endpoint prompt that still exceeds the context window with compaction
# enabled ends the episode as a valid failure (AlphaDiana-dev#332).
CONTEXT_EXHAUSTED_AFTER_COMPACTION = "context_exhausted_after_compaction"
_SHARED_KEYS = frozenset(
    {
        "context_window",
        "max_tokens",
        "runtime_settings",
        "reasoning",
        "sampling_params",
        "thinking_budget",
        "presence_penalty",
    }
)


def shared_pi_settings(config: dict) -> tuple[dict, dict]:
    """Pi model settings that follow shared_setting, and their provenance."""
    pi = config["pi"]
    endpoint = config.get("endpoint", "vllm")
    shared = SHARED_SETTING
    compaction = shared["compaction"]
    if endpoint == "vllm":
        settings = {
            "context_window": shared["context_window"],
            "reasoning": shared["reasoning"],
            "runtime_settings": {
                "context_window": shared["context_window"],
                "output_budget": "remaining_context",
                "sampling": dict(shared["sampling"]),
                "reasoning": shared["reasoning"],
                "compaction": dict(compaction),
                "transient_retries": TRANSIENT_RETRY["max_retries"],
            },
        }
        max_output, sampling = "remaining_context", dict(shared["sampling"])
    else:
        sampling = {
            key: shared["sampling"][key]
            for key in config.get("api_sampling", ("temperature", "top_p"))
        }
        settings = {
            "context_window": shared["context_window"],
            "reasoning": shared["reasoning"],
            "max_tokens": pi["max_tokens"],
            "sampling_params": dict(sampling),
        }
        max_output = pi["max_tokens"]
    provenance = {
        "protocol": "alphaapollo/docs/domains/shared_setting.md",
        "endpoint": endpoint,
        "context_window": shared["context_window"],
        "max_output_tokens": max_output,
        # Bridge default for a 131,072 window: reserve 16384, keep 20000.
        "compaction": dict(compaction),
        "reasoning": shared["reasoning"],
        "sampling": sampling,
        "override": None,
    }
    label = config.get("shared_setting_override")
    differing = {
        key: pi[key]
        for key in _SHARED_KEYS & set(pi)
        if not (endpoint == "api" and key == "max_tokens")
        and pi[key] != settings.get(key)
    }
    if differing:
        if not label:
            raise ValueError(
                f"pi settings {sorted(differing)} differ from shared_setting; set "
                "shared_setting_override to a label to run them deliberately"
            )
        settings.update(differing)
        provenance["override"] = {"label": label, "settings": differing}
    return settings, provenance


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
_OWN_OPTIONS = frozenset(
    {
        "mode",
        "pi",
        "tool_session",
        "endpoint_timeout",
        "endpoint",
        "api_sampling",
        "shared_setting_override",
    }
)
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
    endpoint = config.get("endpoint", "vllm")
    if endpoint not in ENDPOINTS:
        raise ValueError(f"endpoint must be one of {list(ENDPOINTS)}")
    if endpoint == "api" and (
        type(pi.get("max_tokens")) is not int or pi["max_tokens"] < 8192
    ):
        raise ValueError(
            "an api endpoint needs pi.max_tokens: the largest output the provider "
            "accepts (at least 8192), since it has no /tokenize for the remaining context"
        )
    api_sampling = config.get("api_sampling", ("temperature", "top_p"))
    if not set(api_sampling) <= set(SHARED_SETTING["sampling"]):
        raise ValueError(
            "api_sampling names shared sampling fields the provider supports"
        )
    if "shared_setting_override" in config and (
        not isinstance(config["shared_setting_override"], str)
        or not config["shared_setting_override"].strip()
    ):
        raise ValueError("shared_setting_override must be a non-empty label")
    shared_pi_settings(config)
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


def _write_served_done(served: Path, report: dict, *, mode: str, model: str) -> None:
    """Atomically write the served episode completion report if not yet present."""
    from alphaapollo.reasoning.agents.external.agents.served import (
        DONE_FILE,
        SERVED_SCHEMA,
    )

    done_path = served / DONE_FILE
    if done_path.exists():
        return
    payload = {
        **report,
        "schema": SERVED_SCHEMA,
        "agent": {"harness": "diana-pi", "mode": mode, "model": model},
    }
    temporary = served / f".{DONE_FILE}.tmp"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, done_path)


def _invoke_pi_session(
    pi, pi_task: BenchmarkTask, session, *, started: float
) -> AgentResponse:
    """Run Pi inside an active MCP session, turning shared-compaction exhaustion into a valid stop."""
    with session:
        try:
            pi_response = pi._solve(
                pi_task, tool_session=session, started=started, allow_empty_stop=True
            )
        except NativeHarnessError as exc:
            exhaustion = getattr(exc, "context_exhaustion", None)
            if exhaustion is None:
                raise
            # The prompt still exceeded the context window with shared
            # compaction enabled: the method's own stop, a valid failure.
            # Native evidence decides the outcome.
            pi_response = getattr(exc, "partial_response", None) or AgentResponse(
                answer=None
            )
            pi_response.answer = ""
            pi_response.finish_reason = CONTEXT_EXHAUSTED_AFTER_COMPACTION
            pi_response.metadata["context_exhaustion"] = exhaustion
            pi_response.response_json.update(getattr(exc, "pi_settings", {}))
    session.raise_if_failed(require_ready=True)
    return pi_response


def _record_pi_failure(
    response: AgentResponse, exc: Exception, session, *, credentials: tuple
) -> None:
    """Persist redacted partial trajectory/stderr metadata for a failed Pi run."""
    from alphadiana.harness._native.evidence import redact_payload

    partial = getattr(exc, "partial_response", None) or AgentResponse(answer=None)
    response.trajectory = redact_payload(partial.trajectory, credentials=credentials)
    runtime = getattr(exc, "runtime_metadata", None) or {}
    stderr = getattr(exc, "native_stderr", None)
    # A run stopped with its episode keeps what its events trace holds.
    response.reasoning_trajectory = redact_payload(
        partial.reasoning_trajectory, credentials=credentials
    )
    response.token_usage = dict(partial.token_usage or {})
    response.metadata["pi"] = redact_payload(
        {
            "finish_reason": partial.finish_reason,
            "token_usage": partial.token_usage,
            "trajectory_source": partial.metadata.get("trajectory_source"),
            "model_proxy": runtime.get("model_proxy"),
            "mcp_tool_session": session.receipt(),
            # What Podman/Pi printed (tail, credentials redacted) and
            # the exact container argv, to reproduce the failure.
            "native_stderr": stderr,
            "podman_create_argv": runtime.get("podman_create_argv"),
            "podman_network": runtime.get("podman_network"),
        },
        credentials=credentials,
    )
    if isinstance(stderr, str) and stderr.strip():
        tail = redact_payload(stderr.strip()[-600:], credentials=credentials)
        raise RuntimeError(f"{exc}; native stderr tail: {tail}") from exc


def _validate_and_record_pi_response(
    response: AgentResponse,
    pi_response: AgentResponse,
    *,
    expected_retry: dict,
    credentials: tuple,
) -> AgentResponse:
    """Verify Pi honored image input and retry settings, then attach redacted metadata."""
    from alphadiana.harness._native.evidence import redact_payload

    model_input = (pi_response.response_json or {}).get("model_input")
    if not isinstance(model_input, list) or "image" not in model_input:
        # An older Pi bridge (for example a stale Podman image) ignores
        # input_modalities; its text-only run must not become a score.
        raise _ServedEpisodeError(
            f"Pi's model entry accepted {model_input!r}, not camera images; "
            "rebuild the Pi image from this Diana revision",
            "agent_model_text_only",
        )
    policy = (pi_response.response_json or {}).get("retry_policy") or {}
    if policy.get("maxRetries") != expected_retry["max_retries"] or policy.get(
        "baseDelayMs"
    ) != int(expected_retry["base_delay_s"] * 1000):
        raise _ServedEpisodeError(
            f"Pi ran with retry policy {policy!r}, not the configured "
            "transient_retry; rebuild the Pi image from this Diana revision",
            "agent_retry_policy",
        )
    pi_response = AgentResponse(
        **redact_payload(asdict(pi_response), credentials=credentials)
    )
    response.trajectory = pi_response.trajectory
    response.reasoning_trajectory = pi_response.reasoning_trajectory
    response.raw_output = pi_response.raw_output
    receipt = pi_response.metadata.get("mcp_tool_session") or {}
    response.metadata["pi"] = {
        # Every transient-error retry Pi made, with its delay and error.
        "transient_retries": (pi_response.response_json or {}).get(
            "transient_retries", []
        ),
        "podman_create_argv": pi_response.metadata.get("podman_create_argv"),
        # Per request: prompt tokens and the output budget actually sent.
        "runtime_budgets": (pi_response.response_json or {}).get("runtime_budgets", []),
        "continue_nudges": len(receipt.get("continue_nudges", [])),
        **(
            {"context_exhaustion": pi_response.metadata["context_exhaustion"]}
            if "context_exhaustion" in pi_response.metadata
            else {}
        ),
        "finish_reason": pi_response.finish_reason,
        "wall_time_sec": pi_response.wall_time_sec,
        "token_usage": pi_response.token_usage,
        "mcp_tool_session": pi_response.metadata.get("mcp_tool_session"),
    }
    return pi_response


class _WorkerStopped(_ServedEpisodeError):
    """The Apollo episode ended before Pi could act in it: never a Pi result."""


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
        if process and config.get("endpoint", "vllm") == "vllm":
            from alphadiana.harness._native.deploy.bridge import _pi_sdk_root

            # The remaining-context runtime loads Pi's SDK beside pi_bin; a
            # wrapper outside node_modules must fail here, not in an episode.
            try:
                _pi_sdk_root(pi["pi_bin"])
            except ValueError as exc:
                raise ValueError(
                    f"pi_bin {pi['pi_bin']} is not inside the pinned Pi package "
                    f"(node_modules/@earendil-works/pi-coding-agent): {exc}"
                ) from exc
        self.pi_identity = {
            "runtime": "process" if process else "podman",
            "version": require_pinned_pi(pi["pi_bin"])
            if process
            else pinned_pi_version(),
            **({} if process else {"image": pi.get("image")}),
        }
        # Hydra resolves the served model label when the gate and the episode
        # worker compose their recipes. Both must see the same method identity.
        super().setup(
            apollo_options(config),
            recipe_env={
                "ALPHAAPOLLO_SERVED_MODEL_LABEL": f"diana-pi:{config['mode']}:{pi['model']}"
            },
        )
        if self.provenance is not None:
            # A reportable run refuses, before any episode, a recipe whose agent
            # Apollo would launch itself instead of serving the episode to Pi.
            for path, recipe in self.provenance["recipes"].items():
                agents = {
                    runtime.get("agent")
                    for runtime in (recipe.get("runtimes") or {}).values()
                    if runtime.get("agent") is not None
                }
                if agents != {"served"}:
                    raise ValueError(
                        f"{path}: apollo_robot_pi requires the served agent runtime "
                        f"(found {sorted(agents)})"
                    )
        # Every running Pi, so begin_termination can stop it with its worker.
        self._running_pis: dict[int, object] = {}
        self._running_lock = threading.Lock()
        self.config.update(
            {key: copy.deepcopy(config[key]) for key in _OWN_OPTIONS & set(config)}
        )
        # Validate Pi and its tool session once with a placeholder directory.
        self._pi_agent(Path("/served"), timeout=AGENT_EPISODE_CLOCK_S + _PI_GRACE_S)

    def begin_termination(self) -> None:
        """SIGTERM every in-flight worker and stop every running Pi; never block."""
        super().begin_termination()
        with self._running_lock:
            running = list(self._running_pis.values())
        for pi in running:
            threading.Thread(target=_stop_pi, args=(pi,), daemon=True).start()

    def _pi_agent(self, served: Path, *, timeout: float):
        from alphadiana.harness.pi.agent import PiAgent

        # One Pi per task: concurrent episodes never share mutable Pi settings.
        agent = PiAgent()
        shared, _ = shared_pi_settings(self.config)
        pi = copy.deepcopy(self.config["pi"])
        if pi.get("runtime") != "process":
            # pi-coding gives the model a shell: the container gets no network,
            # only a per-task model proxy and its own tool session (no model key).
            pi["network_isolation"] = True
        agent.setup(
            {
                "input_modalities": list(IMAGE_INPUT),
                "transient_retry": dict(TRANSIENT_RETRY),
                **pi,
                **shared,
                "tool_session": tool_session_settings(self.config, served),
                "timeout": timeout,
            }
        )
        return agent

    def _drive_served_episode(
        self,
        served: Path,
        response: AgentResponse,
        agent: dict,
        lock: threading.Lock,
        thread: threading.Thread,
    ) -> tuple[dict | None, Exception | None]:
        """Await the served endpoint, run Pi, and classify any outside-agent failure."""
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
        except _WorkerStopped as exc:
            # A worker error explains itself in _run_worker; a clean exit still leaves
            # an episode Pi never acted in, so it is never scored as a baseline.
            failure = exc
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
            with self._running_lock:
                self._running_pis.pop(id(agent["pi"]), None)
        return report, failure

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
            SERVED_AGENT_DIR_ENV,
        )

        served = directory / "served"
        served.mkdir(mode=0o700)
        model = self.config["pi"].get("model", "")
        environment[SERVED_AGENT_DIR_ENV] = str(served)
        response.metadata["general_baseline"] = {
            "mode": self.config["mode"],
            "model": model,
            "pi": dict(self.pi_identity),
            "model_settings": shared_pi_settings(self.config)[1],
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
        report, failure = self._drive_served_episode(
            served, response, agent, lock, thread
        )
        if report is not None:
            _write_served_done(served, report, mode=self.config["mode"], model=model)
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
                raise _WorkerStopped(
                    "The Apollo worker exited without publishing a served endpoint; "
                    "its recipe must use the served agent runtime",
                    "served_endpoint_missing",
                )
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
            if not worker.is_alive() or self.terminating:
                raise _WorkerStopped(
                    "The served episode ended before Pi started", "pi_not_started"
                )
            agent["pi"] = pi
        with self._running_lock:
            self._running_pis[id(pi)] = pi
        session = TaskToolSession(
            pi.config["tool_session"],
            task_id=task_id,
            tool_ids=list(GENERAL_ROBOT_TOOLS),
            local=pi.config.get("runtime") == "process",
            isolated=pi.config.get("network_isolation") is True,
            remaining_timeout=remaining,
        )
        credentials = session.credentials + (self.config["pi"].get("api_key"),)
        started = time.monotonic()
        try:
            pi_response = _invoke_pi_session(pi, pi_task, session, started=started)
        except Exception as exc:
            _record_pi_failure(response, exc, session, credentials=credentials)
            raise
        pi_response.metadata["mcp_tool_session"] = session.receipt()
        pi_response.wall_time_sec = time.monotonic() - started
        return _validate_and_record_pi_response(
            response,
            pi_response,
            expected_retry=pi.config["transient_retry"],
            credentials=credentials,
        )


def podman_dry_run(experiment_path: str) -> dict:
    """The container the served pi-coding path would create, without running it."""
    import shlex
    import tempfile

    from alphadiana.harness._native.invocation import podman_create_argv
    from alphadiana.harness.pi.agent import PiAgent
    from alphadiana.workflows.config.experiment_config import ExperimentConfig

    config = ExperimentConfig.from_yaml(experiment_path).agent_config
    validate_robot_pi_config(config)
    if config["pi"].get("runtime") == "process":
        raise ValueError("this experiment runs Pi as a host process, not in Podman")
    agent = object.__new__(ApolloRobotPiAgent)
    agent.config = copy.deepcopy(config)
    served = Path(tempfile.gettempdir()) / "served"
    shared, _ = shared_pi_settings(agent.config)
    pi_config = {
        "input_modalities": list(IMAGE_INPUT),
        "transient_retry": dict(TRANSIENT_RETRY),
        **copy.deepcopy(config["pi"]),
        **shared,
        "network_isolation": True,
        "tool_session": tool_session_settings(agent.config, served),
    }
    pi = object.__new__(PiAgent)
    pi.config = pi_config
    pi.execution_id = "0" * 32
    root = Path(tempfile.gettempdir()) / "diana-harness-DRYRUN"
    spec = pi.container_spec(
        name="diana-pi-DRYRUN",
        container_user="1000:1000",
        model_network="none",
        volumes=[
            f"{root / 'public'}:/input:ro",
            f"{root / 'trace'}:/diana-trace:rw",
            f"{root / 'sockets'}:/diana-sockets:ro",
        ],
        work_options=["--tmpfs=/work:rw,mode=1777"],
        log_path=root / "runtime-logs" / "native.log",
    )
    create = podman_create_argv(spec)
    return {
        "create": shlex.join(create),
        "start": "podman start --attach --interactive diana-pi-DRYRUN < request.json",
        # Host-side: the per-task proxy forwards only chat and /tokenize here.
        "api_base": pi_config["api_base"],
        "model_route": "/diana-sockets/model.sock (per-task token, no model key)",
        "mcp_endpoint": "/diana-sockets/tools.sock",
        "mcp_relay": shlex.join(
            [
                pi_config["tool_session"]["server"]["command"],
                *pi_config["tool_session"]["server"]["args"],
            ]
        ),
    }


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m alphadiana.harness.apollo.robotics.robot_pi",
        description="Print the Podman commands of a served pi-coding baseline.",
    )
    parser.add_argument("--dry-run-podman", required=True, metavar="EXPERIMENT_YAML")
    args = parser.parse_args(argv)
    for key, value in podman_dry_run(args.dry_run_podman).items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
