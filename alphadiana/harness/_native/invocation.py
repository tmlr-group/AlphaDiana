"""Native CLI execution in Podman or explicit host processes for trusted tasks."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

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
from alphadiana.harness._native.evidence import (
    _partial_response as _partial_response,
)
from alphadiana.harness._native.process import (
    run_bridge,
)
from alphadiana.harness._native.process import (
    validate_process_settings as validate_process_settings,
)
from alphadiana.harness.base import Agent, AgentResponse


def remove_container(cli: PodmanCLI, container: str) -> None:
    """Bounded force-stop/removal; absent containers are already cleaned."""
    for attempt in range(3):
        try:
            cli.stop(container, stop_timeout=0, timeout=5, check=False)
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


def read_native_log(path):
    """Reassemble trusted conmon partial records, never repair arbitrary JSON."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing owned native response log")
    chunks, pending = [], False
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete native log record")
            fields = line[:-1].split(b" ", 3)
            if (
                len(fields) != 4
                or fields[1] not in {b"stdout", b"stderr"}
                or fields[2] not in {b"P", b"F"}
            ):
                raise ValueError("Malformed native log framing")
            if fields[1] == b"stdout":
                chunks.append(fields[3])
                pending = fields[2] == b"P"
                if not pending:
                    chunks.append(b"\n")
    if pending:
        raise ValueError("Incomplete native stdout record")
    return b"".join(chunks).decode("utf-8")


def decode_native_response(result, runtime, name, execution_id, log_path=None):
    """Recover lost attach delivery only from this normally exited container."""
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        if runtime is None or log_path is None:
            raise
    inspected = json.loads(runtime.inspect(name, timeout=15).stdout)
    if not isinstance(inspected, list) or len(inspected) != 1:
        raise ValueError("Native response container identity mismatch")
    container = inspected[0]
    state = container.get("State", {})
    if (
        container.get("Name", "").lstrip("/") != name
        or container.get("Config", {}).get("Labels", {}).get("alphadiana.execution")
        != execution_id
        or state.get("Status") != "exited"
        or type(state.get("ExitCode")) is not int
        or state["ExitCode"] != 0
        or container.get("RestartCount") != 0
    ):
        raise ValueError(
            "Native response recovery requires its owned successful execution"
        )
    response = json.loads(read_native_log(log_path))
    if isinstance(response, dict):
        details = response.setdefault("response_json", {})
        if not isinstance(details, dict):
            raise ValueError("Malformed native response metadata")
        details["transport_delivery"] = {
            "source": "owned_container_log",
            "attach_stdout_chars": len(result.stdout),
            "resampled": False,
        }
    return response


class _TaskBudgetExpired(TimeoutError):
    """Only the evaluator-owned execution deadline may produce scored zero."""


class NativeHarnessError(RuntimeError):
    """Native failures enter Runner's error path rather than a scored zero."""

    error_type = "native_harness_failure"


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

    def _solve(self, task, sandbox=None, *, tool_session=None, started=None) -> AgentResponse:
        if sandbox is not None:
            raise ValueError(
                "This agent owns Podman isolation; an additional sandbox is unsupported"
            )
        validate_config(self.config, harness=self.name, check_candidate=False)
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
        local = self.config.get("runtime") == "process"
        model_network = None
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
        isolation = (
            "host_process_workspace" if local else "podman_disposable_task_container"
        )
        if not local:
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
                if k not in {"candidate_root", "_execution_id", "tool_session"}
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
                    log_root = root / "runtime-logs"
                    log_root.mkdir(mode=0o700)
                    log_path = log_root / "native.log"
                    log_path.touch(mode=0o600, exist_ok=False)
                    volumes = [f"{public}:/input:ro"]
                    if "candidate_root" in self.config:
                        volumes.append(
                            f"{Path(self.config['candidate_root']).resolve()}:/candidate:ro"
                        )
                    self._containers.add(name)
                    self.runtime.create(
                        self.config["image"],
                        name=name,
                        remove=False,
                        command=["/opt/runtime/bin/python", "/opt/bridge.py"],
                        user="1000:1000",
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
                            "--tmpfs=/work:rw,mode=1777",
                            "--tmpfs=/tmp:rw,mode=1777",
                            "--label",
                            f"alphadiana.execution={self.execution_id}",
                        ],
                        timeout=30,
                    )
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
                    )
                ):
                    raise ValueError("Missing final assistant response")
                if response.get("finish_reason") not in {"stop", "completed", "length"}:
                    raise ValueError("Harness did not complete normally")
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
                    trajectory=response.get("trajectory", []),
                    reasoning_trajectory=response.get("reasoning_trajectory", []),
                    token_usage=response.get("token_usage", {}),
                    response_json=response.get("response_json", {}),
                    finish_reason=response["finish_reason"],
                    wall_time_sec=time.monotonic() - started,
                    metadata={
                        **runtime_metadata,
                        "candidate_digest": self.config.get("candidate_digest"),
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
                if isinstance(exc, (PodmanError, subprocess.CalledProcessError)):
                    failure = exc.result if isinstance(exc, PodmanError) else exc
                    stage = "timeout" if failure.returncode == 124 else "container"
                    try:
                        diagnostic = json.loads(failure.stderr.strip().splitlines()[-1])
                        if diagnostic.get("stage") in {
                            "initialization",
                            "plugin",
                            "execution",
                            "protocol",
                        }:
                            stage = diagnostic["stage"]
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
                error.error_type = f"native_harness_{stage}"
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

    def teardown(self) -> None:
        # Runner may tear down one recreated agent while siblings still solve.
        # Only the outer evaluator may clean the whole execution label.
        for name in tuple(getattr(self, "_containers", ())):
            remove_container(self.runtime, name)
            self._containers.discard(name)
        if getattr(self, "_candidate", None) is not None:
            self._candidate.cleanup()
            self._candidate = None
