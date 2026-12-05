"""Native CLI execution in Podman or explicit host processes for trusted tasks."""

from __future__ import annotations

import copy
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError

from alphadiana.harness._native.configuration import (
    AGENTS as AGENTS,
)
from alphadiana.harness._native.configuration import (
    FIELDS as FIELDS,
)
from alphadiana.harness._native.configuration import (
    IMAGE as IMAGE,
)
from alphadiana.harness._native.configuration import (
    PI_THINKING_LEVELS as PI_THINKING_LEVELS,
)
from alphadiana.harness._native.configuration import (
    _validate_pi_thinking as _validate_pi_thinking,
)
from alphadiana.harness._native.configuration import (
    relative_file as relative_file,
)
from alphadiana.harness._native.configuration import (
    snapshot_candidate,
)
from alphadiana.harness._native.configuration import (
    tree_digest as tree_digest,
)
from alphadiana.harness._native.configuration import (
    validate_config as validate_config,
)
from alphadiana.harness._native.delivery import decode_native_response
from alphadiana.harness._native.deploy.bridge import (
    OUTPUT_FILE_BYTES,
    OUTPUT_TOTAL_BYTES,
    output_file_names,
    validate_pi_model_call_receipt,
)
from alphadiana.harness._native.evidence import (
    _partial_response as _partial_response,
)
from alphadiana.harness._native.evidence import redact_payload
from alphadiana.harness._native.process import (
    run_bridge,
)
from alphadiana.harness._native.process import (
    validate_process_settings as validate_process_settings,
)
from alphadiana.harness.base import Agent, AgentResponse


def exported_response_files(response: dict, requested: list[str]) -> dict[str, str]:
    """Refuse old/incompatible bridges or undeclared exports at the boundary."""
    files = response.get("workspace_file_contents")
    missing = response.get("missing_output_files")
    if not isinstance(files, dict) or not isinstance(missing, list):
        raise TypeError("Native bridge did not report requested output files")
    output_file_names(list(files))
    output_file_names(missing)
    if set(files) & set(missing) or set(files) | set(missing) != set(requested):
        raise ValueError("Native bridge export names differ from requested files")
    sizes = []
    for value in files.values():
        if not isinstance(value, str):
            raise TypeError("Native exports must contain UTF-8 text")
        sizes.append(len(value.encode("utf-8")))
    if (
        any(size > OUTPUT_FILE_BYTES for size in sizes)
        or sum(sizes) > OUTPUT_TOTAL_BYTES
    ):
        raise ValueError("Native exports exceed byte limit")
    return files


def remove_container(cli: PodmanCLI, container: str) -> None:
    """Bounded force-stop/removal; absent containers are already cleaned."""
    for attempt in range(3):
        try:
            cli.stop(container, stop_timeout=0, timeout=10, check=False)
            cli.rm(container, force=True, ignore_missing=True, check=True, timeout=15)
            return
        except PodmanError as exc:
            transient = exc.result.returncode == 124 or any(
                message in exc.result.stderr.lower()
                for message in ("device or resource busy", "being removed")
            )
            if attempt == 2 or not transient:
                raise
            time.sleep(0.1 * 2**attempt)


def cleanup_execution(execution_id: str, runtime: PodmanCLI | None = None) -> None:
    if not re.fullmatch(r"[0-9a-f]{32}", execution_id):
        raise ValueError("Invalid execution identifier")
    cli = runtime or PodmanCLI()
    for container in cli.list_ids(labels={"alphadiana.execution": execution_id}):
        remove_container(cli, container)


def podman_create_argv(spec: dict) -> list[str]:
    """The ``podman create`` argv that ``PodmanCLI.create(**spec)`` runs."""
    from alphacore.execution.container_runtime import podman_cli

    options = podman_cli.PodmanCLI._container_options(
        name=spec["name"],
        env=spec["env"],
        workdir=spec["workdir"],
        user=spec["user"],
        entrypoint=None,
        volumes=spec["volumes"],
        ports=None,
        network=spec["network"],
        remove=spec["remove"],
        extra_args=spec["extra_args"],
    )
    return [
        "podman",
        "create",
        *options,
        podman_cli.normalize_podman_image_ref(spec["image"]),
        *spec["command"],
    ]


class _TaskBudgetExpired(TimeoutError):
    """Only the evaluator-owned execution deadline may produce scored zero."""


class NativeHarnessError(RuntimeError):
    """Native failures enter Runner's error path rather than a scored zero."""

    error_type = "native_harness_failure"


def _trace_partial_response(events_path, runtime_metadata, isolation):
    """The trajectory and usage a stopped Pi run left in its events trace."""
    from .deploy.bridge import pi_trace_projection

    try:
        projection = pi_trace_projection(events_path)
    except OSError:
        return None
    return AgentResponse(
        answer=None,
        trajectory=projection["trajectory"],
        reasoning_trajectory=projection["reasoning_trajectory"],
        token_usage=projection["token_usage"],
        metadata={
            **runtime_metadata,
            "trajectory_source": "pi_events_trace",
            "trace_messages": projection["messages"],
        },
        sandbox_metadata={"isolation_mode": isolation},
    )


def _context_exhaustion(value: object) -> dict | None:
    """Keep only the typed counts and compaction settings of a bridge record."""
    if not isinstance(value, dict):
        return None
    count = value.get("prompt_tokens")
    window = value.get("context_window")
    compaction = value.get("compaction")
    if (
        type(count) is not int
        or type(window) is not int
        or not 0 < window <= count
        or not isinstance(compaction, dict)
        or compaction.get("enabled") is not True
        or any(
            type(compaction.get(key)) is not int
            for key in ("reserve_tokens", "keep_recent_tokens")
        )
    ):
        return None
    return {
        "prompt_tokens": count,
        "context_window": window,
        "compaction": {
            "enabled": True,
            "reserve_tokens": compaction["reserve_tokens"],
            "keep_recent_tokens": compaction["keep_recent_tokens"],
        },
    }


class NativePodmanAgent(Agent):
    """One owned workspace per solve, with an explicit container or process runtime."""

    supports_training_capture = False

    def _capture_class(self):
        from alphadiana.harness.capture.producer import NativeCapture

        return NativeCapture

    def setup(self, config: dict) -> None:
        validate_config(config, harness=self.name, check_candidate=False)
        if config.get("training") is not None and not self.supports_training_capture:
            raise ValueError(
                "native-token training capture is unsupported by this harness"
            )
        self.config = copy.deepcopy(config)
        self._containers = set()
        self._candidate = None
        self.execution_id = config.get("_execution_id") or uuid.uuid4().hex
        try:
            if "candidate_root" in config:
                self._candidate = tempfile.TemporaryDirectory(prefix="diana-candidate-")
                root = Path(self._candidate.name)
                root.chmod(0o755)
                snapshot_candidate(config, root)
                self.config["candidate_root"] = str(root)
            if config.get("runtime") == "process":
                self.runtime = None
                return
            self.runtime = PodmanCLI()
            if not self.runtime.rootless():
                raise ValueError("Native harnesses require rootless Podman")
            if not self.runtime.image_exists(config["image"]):
                raise ValueError(
                    "Pinned harness image is not installed; build/pull it explicitly"
                )
        except BaseException:
            if self._candidate is not None:
                self._candidate.cleanup()
                self._candidate = None
            raise

    def solve(self, task, sandbox=None) -> AgentResponse:
        return self._solve(task, sandbox)

    def _solve(
        self,
        task,
        sandbox=None,
        *,
        tool_session=None,
        started=None,
        retained_workspace: Path | None = None,
        allow_empty_stop: bool = False,
    ) -> AgentResponse:
        if sandbox is not None:
            raise ValueError(
                "This agent owns Podman isolation; an additional sandbox is unsupported"
            )
        validate_config(self.config, harness=self.name, check_candidate=False)
        local = self.config.get("runtime") == "process"
        if retained_workspace is not None:
            if (
                local
                or self.config.get("training") is not None
                or self.config.get("tool_session") is not None
                or tool_session is not None
            ):
                raise ValueError("Retained workspaces require standalone Podman evaluation")
            info = retained_workspace.lstat()
            if (
                not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o700
            ):
                raise ValueError("Retained workspace must be an owned directory with mode 0700")
            retained_workspace = retained_workspace.resolve(strict=True)
            if ":" in str(retained_workspace):
                raise ValueError("Retained workspace path cannot contain a volume separator")
        name = f"diana-{self.name.replace('_', '-')}-{uuid.uuid4().hex}"
        launched = time.monotonic()
        started = launched if started is None else started
        configured_timeout = self.config.get("timeout", 120)
        timeout = None if configured_timeout is None else float(configured_timeout)
        deadline_unix_ms = (
            None if timeout is None
            else (time.time() + timeout - (launched - started)) * 1000
        )
        capture = None
        capture_endpoint = None
        model_network = None
        model_proxy = None
        forwarders = []
        # Isolated: no network; only the model proxy and tool session, by socket.
        isolated = not local and self.config.get("network_isolation") is True
        runtime_metadata = (
            {
                "runtime": "process",
                "native_executable": self.config.get(
                    "pi_bin", self.config.get("dsh_python")
                ),
            }
            if local
            else {"runtime": "podman", "image": self.config["image"], "podman_network": model_network}
        )
        if retained_workspace is not None:
            runtime_metadata["workspace_scope"] = "task"
        if local and sys.platform == "darwin":
            runtime_metadata["process_ownership"] = "macos-seatbelt-label-v1"
        if self.name == "deepseek_harness":
            runtime_metadata["enable_thinking"] = self.config.get("enable_thinking", "endpoint-default")
            if "enable_thinking" in self.config:
                runtime_metadata["thinking_extension"] = "chat-template-kwargs-v1"
                runtime_metadata["sdk_reasoning_effort"] = self.config.get(
                    "reasoning", "off" if self.config["enable_thinking"] is False else "sdk-default"
                )
            for field in ("request_retries", "stream_idle_timeout"):
                runtime_metadata[field] = self.config.get(field, "sdk-default")
            runtime_metadata["shell_mode"] = self.config.get("shell_mode", "persistent")
            runtime_metadata["shell_profile"] = (
                "sdk-minimal/subprocess-v1"
                if runtime_metadata["shell_mode"] == "subprocess"
                else "sdk-minimal/persistent"
            )
        isolation = (
            "host_process_workspace" if local else "podman_disposable_task_container"
        )
        if local and "macos_sandbox" in self.config:
            isolation = "macos_seatbelt_allowlist_v1"
            runtime_metadata["macos_sandbox"] = self.config["macos_sandbox"]
        if isolated:
            model_network = "none"
            runtime_metadata["podman_network"] = model_network
        elif not local:
            try:
                remaining = (
                    None if timeout is None else timeout - (time.monotonic() - started)
                )
                if remaining is not None and remaining <= 0:
                    raise _TaskBudgetExpired()
                try:
                    model_network = self.runtime.host_loopback_network(timeout=remaining)
                except PodmanError as exc:
                    # Only a subprocess timeout under this task's remaining budget
                    # is a task deadline. Exit code 124 alone is not sufficient.
                    if remaining is not None and isinstance(
                        exc.__cause__, subprocess.TimeoutExpired
                    ):
                        raise _TaskBudgetExpired() from None
                    raise
                runtime_metadata["podman_network"] = model_network
                if timeout is not None and time.monotonic() - started >= timeout:
                    raise _TaskBudgetExpired()
            except _TaskBudgetExpired:
                return self._timeout_response(started, timeout, runtime_metadata, isolation)
        with tempfile.TemporaryDirectory(
            prefix="diana-harness-", dir=self.config["process_root"] if local else None
        ) as directory:
            root = Path(directory)
            # Container uid can traverse this public task input, but cannot change it.
            root.chmod(0o755)
            public = root / "public"
            public.mkdir()
            for key, data in task.attachments.items():
                relative = relative_file(key)
                target = public / "attachments" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            tool_client = tool_session.stage(public) if tool_session is not None else None
            # Set public input permissions explicitly, independently of host umask.
            # Only this disposable task projection is made readable, never source
            # workspaces or evaluator evidence. The container mount remains read-only.
            public.chmod(0o755)
            for path in public.rglob("*"):
                path.chmod(0o755 if path.is_dir() else 0o644)
            request_config = {
                k: v
                for k, v in self.config.items()
                if k not in {"candidate_root", "_execution_id", "tool_session", "workspace_output_file"}
            }
            if self.config.get("training") is not None:
                from alphadiana.harness.capture.endpoint import (
                    Backend,
                    TokenCaptureEndpoint,
                )
                from alphadiana.harness.capture.records import capture_config_from_dict

                sample_index = task.metadata.get("sample_index", 0)
                attempt_id = task.metadata.get("execution_id", self.execution_id)
                capture_config = capture_config_from_dict(
                    self.config["training"],
                    task_id=task.task_id,
                    sample_index=sample_index,
                    model_name=self.config["model"],
                    attempt_id=attempt_id,
                )
                if capture_config is not None:
                    capture = self._capture_class()(
                        capture_config.plan,
                        capture_config.task_id,
                        capture_config.sample_index,
                        capture_config.model_name,
                        capture_config.max_calls,
                        require_logprobs=capture_config.require_logprobs,
                        logprob_format=capture_config.logprob_format,
                        attempt_id=capture_config.attempt_id,
                        model_identity=capture_config.plan.model_identity,
                        require_policy_attestation=capture_config.require_policy_attestation,
                        require_model_attestation=capture_config.require_model_attestation,
                        finalize_at_budget=capture_config.finalize_at_budget,
                    )
                    # The backend credential stays on the host.  Pi receives a
                    # short-lived proxy credential and can therefore never
                    # persist or print the model-service key.
                    capture_endpoint = TokenCaptureEndpoint(
                        Backend(
                            self.config["api_base"],
                            self.config.get("api_key") or "keyless",
                        ),
                        capture,
                        # Training requests are forced to ``stream=false``, so
                        # no bytes arrive until generation ends.  The upstream
                        # call is bounded by the remaining task budget, never a
                        # fixed 120-second cap.
                        max(
                            0.001,
                            timeout - (time.monotonic() - started),
                        ),
                        bind_host="127.0.0.1" if local else "0.0.0.0",
                        advertise_host="127.0.0.1"
                        if local
                        else str(
                            self.config["training"].get(
                                "proxy_host", "host.containers.internal"
                            )
                        ),
                    )
                    try:
                        capture_endpoint.start()
                    except Exception:
                        capture_endpoint.close()
                        capture_endpoint = None
                        raise
                    request_config["api_base"] = capture_endpoint.base_url
                    request_config["api_key"] = capture_endpoint.key
                    request_config["training"] = capture_config.to_dict()
            request = {
                "harness": self.name,
                "problem": task.problem,
                "config": request_config,
                "deadline_unix_ms": deadline_unix_ms,
            }
            if tool_client is not None:
                request["tool_session"] = tool_client
            events_path = None
            extra_volumes = []
            if self.name == "pi" and "macos_sandbox" not in self.config:
                # Pi's JSONL events land on the host as they happen, so a run
                # stopped from outside still keeps its trajectory and usage.
                trace = root / "trace"
                trace.mkdir()
                trace.chmod(0o700 if local else 0o777)
                events_path = trace / "pi-events.jsonl"
                request["events_path"] = (
                    str(events_path) if local else "/diana-trace/pi-events.jsonl"
                )
                if not local:
                    extra_volumes.append(f"{trace}:/diana-trace:rw")
            if isolated:
                from .isolation import ModelProxy, UnixForwarder

                sockets = root / "sockets"
                sockets.mkdir()
                sockets.chmod(0o755)
                model_proxy = ModelProxy(
                    self.config["api_base"],
                    self.config.get("api_key"),
                    timeout=None if timeout is None else max(1.0, timeout),
                ).start()
                forwarders.append(
                    UnixForwarder(sockets / "model.sock", model_proxy.port).start()
                )
                request_config["api_key"] = model_proxy.token
                request["isolation"] = {"model_socket": "/diana-sockets/model.sock"}
                if tool_client is not None:
                    port = urlsplit(tool_client["endpoint"]).port
                    forwarders.append(UnixForwarder(sockets / "tools.sock", port).start())
                    request["isolation"]["tool_socket"] = "/diana-sockets/tools.sock"
                extra_volumes.append(f"{sockets}:/diana-sockets:ro")
            if capture is not None:
                request.update(
                    task_id=task.task_id,
                    sample_index=task.metadata.get("sample_index", 0),
                    execution_id=task.metadata.get("execution_id", self.execution_id),
                )
            response = None
            log_path = None
            try:
                if local:
                    remaining = (
                        None
                        if timeout is None
                        else timeout - (time.monotonic() - started)
                    )
                    if remaining is not None and remaining <= 0:
                        raise _TaskBudgetExpired(
                            "Task deadline exhausted before native launch"
                        )
                    try:
                        result = run_bridge(
                            request,
                            public,
                            root,
                            self.config,
                            remaining,
                            self.execution_id,
                        )
                    except subprocess.TimeoutExpired:
                        if remaining is not None:
                            raise _TaskBudgetExpired() from None
                        raise
                else:
                    # Host-only conmon output: never mounted into the agent container.
                    log_root = root / "runtime-logs"
                    log_root.mkdir(mode=0o700)
                    log_path = log_root / "native.log"
                    log_path.touch(mode=0o600, exist_ok=False)
                    volumes = [f"{public}:/input:ro", *extra_volumes]
                    work_options = ["--tmpfs=/work:rw,mode=1777"]
                    container_user = "1000:1000"
                    if retained_workspace is not None:
                        volumes.append(f"{retained_workspace}:/work:rw")
                        # Keep the owner identity on the bind mount, including on Podman 3.
                        work_options = ["--userns=keep-id"]
                        container_user = f"{os.geteuid()}:{os.getegid()}"
                    if "candidate_root" in self.config:
                        volumes.append(
                            f"{Path(self.config['candidate_root']).resolve()}:/candidate:ro"
                        )
                    self._containers.add(name)
                    spec = self.container_spec(
                        name=name,
                        container_user=container_user,
                        model_network=model_network,
                        volumes=volumes,
                        work_options=work_options,
                        log_path=log_path,
                    )
                    # The exact argv, so a failed run can be reproduced by hand.
                    runtime_metadata["podman_create_argv"] = podman_create_argv(spec)
                    options = {key: value for key, value in spec.items() if key != "image"}
                    self.runtime.create(spec["image"], **options, timeout=30)
                    remaining = (
                        None
                        if timeout is None
                        else timeout - (time.monotonic() - started)
                    )
                    if remaining is not None and remaining <= 0:
                        raise _TaskBudgetExpired(
                            "Task deadline exhausted after container creation"
                        )
                    try:
                        result = self.runtime.start_attached(
                            name, input_text=json.dumps(request), timeout=remaining
                        )
                    except PodmanError as exc:
                        # Only start/attach uses the remaining task budget. A timeout
                        # from create/cleanup is infrastructure failure, not a score.
                        if remaining is not None and exc.result.returncode == 124:
                            raise _TaskBudgetExpired() from None
                        raise
                if model_proxy is not None:
                    runtime_metadata["model_proxy"] = model_proxy.receipt()
                response = decode_native_response(
                    result,
                    None if local else self.runtime,
                    name,
                    self.execution_id,
                    log_path,
                )
                if (
                    not isinstance(response, dict)
                    or not isinstance(response.get("answer"), str)
                    or (
                        not response["answer"].strip()
                        and response.get("finish_reason") != "length"
                        and retained_workspace is None
                        and not (allow_empty_stop and response.get("finish_reason") in {"stop", "completed"})
                    )
                ):
                    raise ValueError("Missing final assistant response")
                if response.get("finish_reason") not in {"stop", "completed", "length"}:
                    raise ValueError("Harness did not complete normally")
                if "max_model_calls" in self.config:
                    response_details = response.get("response_json")
                    receipt = (
                        response_details.get("model_call_budget")
                        if isinstance(response_details, dict) else None
                    )
                    validate_pi_model_call_receipt(receipt, self.config["max_model_calls"])
                exported = (
                    exported_response_files(response, self.config["output_files"])
                    if "output_files" in self.config
                    else {}
                )
                training_capture = None
                if capture is not None:
                    training_capture = capture.capture().to_dict()
                    training_capture["harness"] = self.name
                    response["training_capture"] = training_capture
                    # Cross-repository consumers read a slimmed projection and
                    # dereference the full native calls through the evidence
                    # refs; the full capture is stored exactly once.
                    hebe_training = copy.deepcopy(training_capture)
                    hebe_training.pop("calls", None)
                    response["hebe_training"] = hebe_training
                    response_json_value = response.get("response_json")
                    response_json = (
                        dict(response_json_value)
                        if isinstance(response_json_value, dict)
                        else {}
                    )
                    # Keep the exact native requests/responses for replay and
                    # contract audits, referenced rather than duplicated.
                    response_json["native_training_capture"] = {
                        "schema": "alphadiana.native-training-ref.v1",
                        "reference": "metadata.training_capture",
                    }
                    response["response_json"] = response_json
                return AgentResponse(
                    answer=response["answer"],
                    workspace_file_contents=exported,
                    trajectory=response.get("trajectory", []),
                    reasoning_trajectory=response.get("reasoning_trajectory", []),
                    token_usage=response.get("token_usage", {}),
                    response_json=response.get("response_json", {}),
                    finish_reason=response["finish_reason"],
                    wall_time_sec=time.monotonic() - started,
                    metadata={
                        **runtime_metadata,
                        "candidate_digest": self.config.get("candidate_digest"),
                        **(
                            {"missing_output_files": response["missing_output_files"]}
                            if "output_files" in self.config
                            else {}
                        ),
                        "usage_status": "reported"
                        if response.get("token_usage")
                        else "unavailable",
                        **(
                            {"training_capture": training_capture}
                            if training_capture is not None
                            else {}
                        ),
                        **(
                            {"hebe_training": hebe_training}
                            if training_capture is not None
                            else {}
                        ),
                    },
                    sandbox_metadata={"isolation_mode": isolation},
                )
            except _TaskBudgetExpired:
                return self._timeout_response(started, timeout, runtime_metadata, isolation)
            except Exception as exc:
                # Runner treats answer=None as a scored zero. Raise a sanitized
                # error so failed solvers never contribute valid evidence.
                stage = "protocol"
                budget_error = None
                native_stderr = None
                context_exhaustion = None
                if isinstance(exc, (PodmanError, subprocess.CalledProcessError)):
                    failure = exc.result if isinstance(exc, PodmanError) else exc
                    native_stderr = failure.stderr
                    stage = "timeout" if failure.returncode == 124 else "container"
                    try:
                        diagnostic = json.loads(failure.stderr.strip().splitlines()[-1])
                        if diagnostic.get("stage") in {
                            "initialization",
                            "plugin",
                            "execution",
                            "protocol",
                            "tokenize",
                            "context_exhausted",
                        }:
                            stage = diagnostic["stage"]
                        if stage == "context_exhausted":
                            context_exhaustion = _context_exhaustion(
                                diagnostic.get("context_exhaustion")
                            )
                            if context_exhaustion is None:
                                stage = "tokenize"
                        if (
                            stage == "initialization"
                            and diagnostic.get("error") == "PiThinkingBudgetRuntimeError"
                        ):
                            version = diagnostic.get("pi_version")
                            valid_version = isinstance(version, str) and re.fullmatch(
                                r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?", version
                            )
                            detected = f"Pi {version}" if valid_version else "Unverified Pi version"
                            # Render only a validated version and fixed guidance;
                            # arbitrary native diagnostics may contain credentials.
                            budget_error = (
                                f"{detected}: thinking_budget requires Pi >= 0.85.1 "
                                "with thinkingTokenBudgetField support; install a "
                                "compatible Pi or omit thinking_budget"
                            )
                    except (ValueError, IndexError, AttributeError):
                        pass
                elif isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
                    stage = "timeout"
                cause = type(exc).__name__
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", cause):
                    cause = "Exception"
                error = NativeHarnessError(
                    f"Native harness failed during {stage}"
                    + (f": {budget_error}" if budget_error is not None else "")
                    + f" [{cause}]"
                )
                # Public diagnostics contain types/positions, never native content
                # or raw exception messages (which may contain credentials).
                error.cause_type = cause
                if isinstance(exc, json.JSONDecodeError):
                    error.json_error_position = exc.pos
                error.error_type = f"native_harness_{stage}"
                if context_exhaustion is not None:
                    error.context_exhaustion = context_exhaustion
                    inputs = diagnostic.get("model_input")
                    retry = diagnostic.get("retry_policy")
                    error.pi_settings = {
                        "model_input": [
                            kind
                            for kind in ("text", "image")
                            if isinstance(inputs, list) and kind in inputs
                        ],
                        "retry_policy": {
                            key: retry[key]
                            for key in ("maxRetries", "baseDelayMs")
                            if isinstance(retry, dict) and type(retry.get(key)) is int
                        },
                    }
                if isinstance(native_stderr, str) and native_stderr:
                    # Only for callers that persist it deliberately: the tail,
                    # with every credential this task knows redacted.
                    error.native_stderr = redact_payload(
                        native_stderr[-4000:],
                        credentials=(
                            self.config.get("api_key"),
                            getattr(capture_endpoint, "key", None),
                            *(tool_session.credentials if tool_session is not None else ()),
                        ),
                    )
                if model_proxy is not None:
                    runtime_metadata["model_proxy"] = model_proxy.receipt()
                error.runtime_metadata = dict(runtime_metadata)
                if response is None and events_path is not None and events_path.exists():
                    error.partial_response = _trace_partial_response(
                        events_path, runtime_metadata, isolation
                    )
                if response is not None:
                    error.partial_response = _partial_response(
                        response,
                        runtime_metadata=runtime_metadata,
                        isolation=isolation,
                        elapsed=time.monotonic() - started,
                        credentials=(
                            self.config.get("api_key"),
                            getattr(capture_endpoint, "key", None),
                        ),
                    )
                raise error from None
            finally:
                if capture_endpoint is not None:
                    capture_endpoint.close()
                for forwarder in forwarders:
                    forwarder.close()
                if model_proxy is not None:
                    model_proxy.close()
                if not local:
                    remove_container(self.runtime, name)
                    self._containers.discard(name)

    def _timeout_response(self, started, timeout, runtime_metadata, isolation) -> AgentResponse:
        training = self.config.get("training")
        if training is not None and training.get("enabled", True):
            error = NativeHarnessError(
                "Native training capture did not complete before the task deadline"
            )
            error.error_type = "native_harness_training_timeout"
            raise error from None
        return AgentResponse(
            answer=None,
            finish_reason="timeout",
            wall_time_sec=time.monotonic() - started,
            metadata={
                **runtime_metadata,
                "native_harness_timeout_scored_zero": True,
                "native_harness_timeout_seconds": timeout,
                "usage_status": "unavailable",
            },
            sandbox_metadata={"isolation_mode": isolation},
        )

    def container_spec(
        self, *, name, container_user, model_network, volumes, work_options, log_path
    ) -> dict:
        """The ``PodmanCLI.create`` arguments of one task container."""
        return dict(
            image=self.config["image"],
            name=name,
            remove=False,
            command=["/opt/runtime/bin/python", "/opt/bridge.py"],
            user=container_user,
            workdir="/work",
            network=model_network,
            volumes=volumes,
            env={"HOME": "/tmp/home", "PYTHONDONTWRITEBYTECODE": "1"},
            extra_args=[
                "--pull=never",
                "--http-proxy=false",
                "--interactive",
                "--log-driver=k8s-file",
                "--log-opt",
                f"path={log_path}",
                "--read-only",
                "--stop-timeout=0",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                *work_options,
                "--tmpfs=/tmp:rw,mode=1777",
                "--label",
                f"alphadiana.execution={self.execution_id}",
            ],
        )

    def teardown(self) -> None:
        # Runner may tear down one recreated agent while siblings still solve.
        # Only the outer evaluator may clean the whole execution label.
        for name in tuple(getattr(self, "_containers", ())):
            remove_container(self.runtime, name)
            self._containers.discard(name)
        if getattr(self, "_candidate", None) is not None:
            self._candidate.cleanup()
            self._candidate = None
