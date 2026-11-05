"""Shared Podman-managed lifecycle for standard reasoning agent runtimes.

This module stays inside ``alphadiana.harness.environments.container_runtime`` because it is the
approved boundary for Podman lifecycle operations. Agent modules supply narrow
specs; this runtime owns container startup, file injection, process launch,
published-port resolution, readiness polling, artifact collection, and cleanup.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import signal
import shlex
import socket
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphacore.execution.container_runtime.ports import first_published_port


_SECRET_FIELD_NAMES = frozenset({
    "api_key",
    "apikey",
    "authorization",
    "token",
})


@dataclass(frozen=True)
class RuntimeFile:
    """File to copy into the runtime container."""

    container_path: str
    content: bytes | str | None = None
    local_path: str | None = None


@dataclass(frozen=True)
class HTTPHealthcheck:
    """HTTP readiness probe for an OpenAI-compatible gateway/controller."""

    path: str = "/models"
    method: str = "GET"
    token: str = ""
    expected_statuses: tuple[int, ...] = (200, 404, 405)
    interval_sec: float = 2.0
    request_timeout_sec: float = 5.0


HealthcheckProbe = Callable[[str], bool]


@dataclass(frozen=True)
class PodmanAgentSpec:
    """Agent-specific runtime spec consumed by ``PodmanAgentRuntime``."""

    adapter_name: str
    image: str
    run_command: str
    exposed_port: int | None
    workdir: str = "/workspace"
    env: Mapping[str, str] = field(default_factory=dict)
    ports: Mapping[int | str, int | str | None] | None = None
    network: str | None = None
    extra_args: Sequence[str] = field(default_factory=tuple)
    container_entrypoint: str | None = "/bin/sh"
    container_command: Sequence[str] = ("-c", "sleep infinity")
    install_commands: Sequence[str] = field(default_factory=tuple)
    files: Sequence[RuntimeFile] = field(default_factory=tuple)
    safe_config_paths: Sequence[str] = field(default_factory=tuple)
    artifact_paths: Sequence[str] = field(default_factory=tuple)
    api_base_suffix: str = "/v1"
    healthcheck: HTTPHealthcheck | HealthcheckProbe | None = None
    process_log_path: str = "/tmp/alphadiana-agent-runtime.log"
    startup_timeout: float = 180.0
    request_timeout: float = 600.0
    cleanup_timeout: float = 30.0
    name_prefix: str = "alphadiana-agent"
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def port_mapping(self) -> Mapping[int | str, int | str | None]:
        if str(self.network or "").strip() == "host":
            return {}
        if self.exposed_port is None and self.ports is None:
            return {}
        if self.ports is not None:
            return self.ports
        return {self.exposed_port: None}


@dataclass(frozen=True)
class PodmanAgentRuntimeResult:
    """Successful runtime startup result."""

    container_id: str
    api_base: str
    metadata: dict[str, Any]
    logs: str = ""
    config_snapshots: dict[str, str] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)
    process_id: str = ""


class PodmanAgentRuntimeError(RuntimeError):
    """Structured Podman agent runtime failure."""

    def __init__(self, message: str, *, payload: Mapping[str, Any]) -> None:
        self.payload = dict(payload)
        super().__init__(message)


class PodmanAgentRuntime:
    """Podman lifecycle engine for agent gateway/controller/bridge containers."""

    def __init__(self, *, runtime: PodmanCLI | None = None) -> None:
        self._runtime = runtime or PodmanCLI()
        self._container_id = ""
        self._spec: PodmanAgentSpec | None = None
        self._api_base = ""
        self._process_id = ""
        self._owned_host_port: int | None = None
        self._runtime_identity: dict[str, Any] = {}
        self._preflight_outputs: list[dict[str, str]] = []

    @property
    def container_id(self) -> str:
        return self._container_id

    @property
    def api_base(self) -> str:
        return self._api_base

    def reap_orphans(self, spec: PodmanAgentSpec) -> int:
        """Force-remove stale containers from previous crashed runs.

        ``podman stop`` followed by a SIGKILL on the parent process leaves the
        rootless sidecar tree (slirp4netns / conmon / agent gateway / sleep
        infinity) behind. ``podman rm --force`` is the documented way to clean
        the network namespace and reap those sidecars. Calling this before
        ``start()`` makes every fresh run idempotently clean up after the
        previous one (finding #14).

        Only containers whose podman state is *not* running are reaped. A
        concurrent cell of the same agent type (e.g. three parallel OpenCode
        full-run cells) holds a name-prefix match while still in use, and
        force-removing it mid-task causes the controller to exit 255 with
        ``container has already been removed``. The exited / created / dead
        filter is the conservative scope: still cleans up the crashed-run
        case while leaving live containers from sibling cells untouched.

        Returns the number of containers removed.
        """
        try:
            listing = self._runtime._run(
                [
                    "ps",
                    "-a",
                    "--filter", "status=exited",
                    "--filter", "status=created",
                    "--filter", "status=dead",
                    "--format", "{{.ID}} {{.Names}}",
                ],
                check=False,
            )
        except Exception:
            return 0
        if listing.returncode != 0:
            return 0
        prefix = f"{spec.name_prefix}-{spec.adapter_name}-"
        removed = 0
        for line in (listing.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            cid, name = parts
            if not name.startswith(prefix):
                continue
            try:
                self._runtime.rm(cid, force=True, volumes=True, check=False)
                removed += 1
            except Exception:
                pass
        return removed

    def start(self, spec: PodmanAgentSpec) -> PodmanAgentRuntimeResult:
        """Start the runtime container and wait for readiness."""

        self._spec = spec
        container_id = ""
        try:
            # Reap any orphans matching this spec's name pattern before we
            # claim a new host port (#14).
            try:
                self.reap_orphans(spec)
            except Exception:
                pass
            self._ensure_host_network_port_available(spec)
            name = f"{spec.name_prefix}-{spec.adapter_name}-{uuid.uuid4().hex[:10]}"
            result = self._runtime.run(
                spec.image,
                name=name,
                command=list(spec.container_command),
                detach=True,
                env=dict(spec.env),
                # A pinned controller image need not contain the task workspace.
                # Start the container at its root; agent commands use spec.workdir.
                workdir="/",
                ports=spec.port_mapping(),
                network=spec.network,
                entrypoint=spec.container_entrypoint,
                remove=False,
                extra_args=list(spec.extra_args),
                timeout=spec.startup_timeout,
            )
            container_id = result.stdout.strip()
            self._container_id = container_id
            self._runtime_identity = self._inspect_runtime_identity(container_id)

            self._runtime.exec(
                container_id,
                ["mkdir", "-p", "--", spec.workdir],
                workdir="/",
                timeout=spec.startup_timeout,
                check=True,
            )
            self._copy_files(spec, container_id)
            self._run_install_commands(spec, container_id)
            self._process_id = self._launch_process(spec, container_id)
            self._owned_host_port = _host_network_port(spec)
            self._api_base = self._resolve_api_base(spec, container_id)
            self._wait_until_ready(spec, self._api_base)

            logs = self._logs(container_id)
            config_snapshots = self._collect_text_paths(
                container_id,
                spec.safe_config_paths,
                sanitize=True,
            )
            artifacts = self._collect_text_paths(
                container_id,
                spec.artifact_paths,
                sanitize=False,
            )
            return PodmanAgentRuntimeResult(
                container_id=container_id,
                api_base=self._api_base,
                metadata=self._metadata(spec, container_id, self._api_base),
                logs=logs,
                config_snapshots=config_snapshots,
                artifacts=artifacts,
                process_id=self._process_id,
            )
        except Exception as exc:
            if isinstance(exc, PodmanAgentRuntimeError):
                error = exc
            else:
                error = self._runtime_error(
                    spec,
                    stage="startup",
                    message=f"{spec.adapter_name} Podman runtime startup failed: {exc}",
                    exc=exc,
                    container_id=container_id,
                )
            if container_id:
                self.cleanup(check=False)
            raise error from exc

    def collect_artifacts(self) -> PodmanAgentRuntimeResult:
        """Collect current logs/config snapshots/artifacts for a running runtime."""

        spec = self._require_spec()
        container_id = self._container_id
        return PodmanAgentRuntimeResult(
            container_id=container_id,
            api_base=self._api_base,
            metadata=self._metadata(spec, container_id, self._api_base),
            logs=self._logs(container_id),
            config_snapshots=self._collect_text_paths(
                container_id,
                spec.safe_config_paths,
                sanitize=True,
            ),
            artifacts=self._collect_text_paths(
                container_id,
                spec.artifact_paths,
                sanitize=False,
            ),
            process_id=self._process_id,
        )

    def cleanup(self, *, check: bool = False) -> None:
        """Stop and remove the owned container."""

        spec = self._spec
        container_id = self._container_id
        if not container_id:
            return
        timeout = spec.cleanup_timeout if spec else 30.0
        stop_error: Exception | None = None
        try:
            if spec is not None and self._process_id:
                self._terminate_process_group(container_id, self._process_id, timeout=timeout)
            _terminate_container_process_tree(container_id, include_supervisors=False)
            if spec is not None and self._owned_host_port is not None:
                self._terminate_host_port_listeners(spec, self._owned_host_port)
            # The stop grace is inside the client command ceiling. Reserve time
            # for the engine's forced stop and response, within owned cleanup.
            stop_grace = max(0, int(timeout - min(5.0, timeout / 2)))
            self._runtime.stop(container_id, stop_timeout=stop_grace, timeout=timeout, check=check)
        except Exception as exc:
            stop_error = exc
        finally:
            try:
                self._runtime.rm(container_id, force=True, volumes=True, timeout=timeout, check=check)
            finally:
                if spec is not None and self._owned_host_port is not None:
                    self._terminate_host_port_listeners(spec, self._owned_host_port)
                _terminate_container_process_tree(container_id, include_supervisors=True)
            self._container_id = ""
            self._api_base = ""
            self._process_id = ""
            self._owned_host_port = None
            self._runtime_identity = {}
            self._preflight_outputs = []
        if stop_error is not None and check:
            raise stop_error

    def exec(
        self,
        command: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        workdir: str | None = None,
        timeout: float | None = None,
        check: bool = True,
    ) -> Any:
        """Run a command inside the owned runtime container."""

        spec = self._require_spec()
        container_id = self._container_id
        if not container_id:
            raise RuntimeError("PodmanAgentRuntime has no active container")
        return self._runtime.exec(
            container_id,
            command,
            env=env,
            workdir=workdir or spec.workdir,
            timeout=timeout if timeout is not None else spec.request_timeout,
            check=check,
        )

    def read_text(
        self,
        path: str,
        *,
        max_bytes: int,
        timeout: float = 30.0,
    ) -> str:
        """Copy a bounded regular file without relying on exec stdout transport.

        Some Podman/conmon versions return success with truncated stdout for
        large ``exec cat`` responses. File copying uses the archive transport;
        reject incomplete copies, symlinks and files that exceed the bound.
        """
        if max_bytes < 0:
            raise ValueError("max_bytes must be nonnegative")
        if not self._container_id:
            raise RuntimeError("PodmanAgentRuntime has no active container")
        size_result = self.exec(
            ["stat", "-c", "%s", "--", path], timeout=timeout,
        )
        expected_size = int(size_result.stdout.strip())
        if expected_size < 0 or expected_size > max_bytes:
            raise ValueError(f"Runtime file exceeds {max_bytes} byte limit: {path}")
        with tempfile.TemporaryDirectory(prefix="alphadiana-capture-") as directory:
            target = Path(directory) / "snapshot"
            self._runtime.cp(
                f"{self._container_id}:{path}", str(target),
                timeout=timeout, check=True,
            )
            if target.is_symlink() or not target.is_file():
                raise ValueError(f"Runtime artifact is not a regular file: {path}")
            if target.stat().st_size != expected_size:
                raise ValueError(f"Runtime artifact changed size or copy is incomplete: {path}")
            return target.read_text(encoding="utf-8", errors="replace")

    def _copy_files(self, spec: PodmanAgentSpec, container_id: str) -> None:
        for item in spec.files:
            parent = posixpath.dirname(item.container_path)
            if parent:
                self._runtime.exec(
                    container_id,
                    ["mkdir", "-p", parent],
                    timeout=spec.startup_timeout,
                    check=True,
                )
            if item.local_path:
                self._runtime.cp(
                    str(item.local_path),
                    f"{container_id}:{item.container_path}",
                    timeout=spec.startup_timeout,
                )
                continue
            content = item.content if item.content is not None else b""
            if isinstance(content, str):
                content = content.encode("utf-8")
            with tempfile.NamedTemporaryFile() as tmp:
                tmp.write(content)
                tmp.flush()
                self._runtime.cp(
                    tmp.name,
                    f"{container_id}:{item.container_path}",
                    timeout=spec.startup_timeout,
                )

    def _run_install_commands(self, spec: PodmanAgentSpec, container_id: str) -> None:
        self._preflight_outputs = []
        for command in spec.install_commands:
            if not str(command).strip():
                continue
            result = self._runtime.exec(
                container_id,
                ["/bin/sh", "-c", str(command)],
                workdir=spec.workdir,
                timeout=spec.startup_timeout,
                check=True,
            )
            self._preflight_outputs.append({
                "command": str(command),
                "stdout": (result.stdout or "")[-2000:],
                "stderr": (result.stderr or "")[-2000:],
            })

    def _inspect_runtime_identity(self, container_id: str) -> dict[str, Any]:
        try:
            result = self._runtime.inspect(container_id, check=False)
            if result.returncode != 0:
                return {}
            payload = json.loads(result.stdout or "[]")
            item = payload[0] if isinstance(payload, list) and payload else payload
            if not isinstance(item, dict):
                return {}
            config = item.get("Config") if isinstance(item.get("Config"), dict) else {}
            return {
                "runtime_image_id": str(item.get("Image") or ""),
                "runtime_image_name": str(item.get("ImageName") or config.get("Image") or ""),
                "runtime_entrypoint": config.get("Entrypoint"),
                "runtime_command": config.get("Cmd"),
            }
        except Exception:
            return {}

    def _launch_process(self, spec: PodmanAgentSpec, container_id: str) -> str:
        if not str(spec.run_command or "").strip():
            return ""
        launcher = (
            "if command -v setsid >/dev/null 2>&1; then "
            f"exec setsid /bin/sh -c {shlex.quote(spec.run_command)}; "
            "else "
            f"exec /bin/sh -c {shlex.quote(spec.run_command)}; "
            "fi"
        )
        command = (
            f"nohup /bin/sh -c {shlex.quote(launcher)} "
            f">> {shlex.quote(spec.process_log_path)} 2>&1 & echo $!"
        )
        result = self._runtime.exec(
            container_id,
            ["/bin/sh", "-c", command],
            workdir=spec.workdir,
            timeout=spec.startup_timeout,
            check=True,
        )
        return result.stdout.strip()

    def _terminate_process_group(self, container_id: str, process_id: str, *, timeout: float) -> None:
        pid = str(process_id or "").strip().splitlines()[-1] if str(process_id or "").strip() else ""
        if not pid.isdigit():
            return
        command = (
            f"kill -TERM -- -{pid} 2>/dev/null || true; "
            f"kill -TERM {pid} 2>/dev/null || true; "
            "sleep 0.5; "
            f"kill -KILL -- -{pid} 2>/dev/null || true; "
            f"kill -KILL {pid} 2>/dev/null || true"
        )
        try:
            self._runtime.exec(
                container_id,
                ["/bin/sh", "-c", command],
                timeout=min(max(float(timeout), 1.0), 10.0),
                check=False,
            )
        except Exception:
            return

    def _ensure_host_network_port_available(self, spec: PodmanAgentSpec) -> None:
        port = _host_network_port(spec)
        if port is None:
            return
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            result = sock.connect_ex(("127.0.0.1", port))
        if result != 0:
            return
        raise PodmanAgentRuntimeError(
            f"{spec.adapter_name} Podman host-network port {port} is already in use",
            payload={
                "stage": "host_port_preflight",
                "adapter_name": spec.adapter_name,
                "container_id": "",
                "command": spec.run_command,
                "port": port,
                "metadata": self._metadata(spec, "", ""),
            },
        )

    def _terminate_host_port_listeners(self, spec: PodmanAgentSpec, port: int) -> None:
        pids = _host_listener_pids(port)
        if not pids:
            return
        owned_pids = [pid for pid in pids if _looks_like_agent_process(pid, spec)]
        if not owned_pids:
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for pid in owned_pids:
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    continue
                except PermissionError:
                    continue
            if sig == signal.SIGTERM:
                time.sleep(0.5)

    def _resolve_api_base(self, spec: PodmanAgentSpec, container_id: str) -> str:
        if spec.exposed_port is None:
            return ""
        if str(spec.network or "").strip() == "host":
            suffix = str(spec.api_base_suffix or "").strip()
            if suffix and not suffix.startswith("/"):
                suffix = f"/{suffix}"
            return f"http://127.0.0.1:{spec.exposed_port}{suffix}"
        deadline = time.monotonic() + float(spec.startup_timeout)
        last_output = ""
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                result = self._runtime.port(
                    container_id,
                    spec.exposed_port,
                    timeout=min(5.0, max(0.1, float(spec.startup_timeout))),
                )
                last_output = result.stdout
                published = first_published_port(
                    result.stdout,
                    container_port=spec.exposed_port,
                    protocol="tcp",
                )
                if published is not None:
                    suffix = str(spec.api_base_suffix or "").strip()
                    if suffix and not suffix.startswith("/"):
                        suffix = f"/{suffix}"
                    return f"{published.api_base.rstrip('/')}{suffix}"
            except Exception as exc:
                last_error = exc
            time.sleep(0.2)
        raise self._runtime_error(
            spec,
            stage="port_resolution",
            message=f"{spec.adapter_name} Podman runtime could not resolve port {spec.exposed_port}",
            exc=last_error,
            container_id=container_id,
            port_output=last_output,
        )

    def _wait_until_ready(self, spec: PodmanAgentSpec, api_base: str) -> None:
        deadline = time.monotonic() + float(spec.startup_timeout)
        last_error: Exception | None = None
        interval = 0.1
        if isinstance(spec.healthcheck, HTTPHealthcheck):
            interval = spec.healthcheck.interval_sec
        while time.monotonic() < deadline:
            try:
                if self._is_ready(spec, api_base):
                    return
            except Exception as exc:
                last_error = exc
            time.sleep(max(0.1, interval))
        message = f"{spec.adapter_name} Podman runtime did not become ready"
        if last_error is not None:
            message = f"{message}: {last_error}"
        raise self._runtime_error(
            spec,
            stage="healthcheck",
            message=message,
            exc=last_error,
            container_id=self._container_id,
        )

    def _is_ready(self, spec: PodmanAgentSpec, api_base: str) -> bool:
        if spec.healthcheck is None:
            return True
        if callable(spec.healthcheck) and not isinstance(spec.healthcheck, HTTPHealthcheck):
            return bool(spec.healthcheck(api_base))

        import httpx

        healthcheck = spec.healthcheck
        assert isinstance(healthcheck, HTTPHealthcheck)
        url = f"{api_base.rstrip('/')}/{healthcheck.path.lstrip('/')}"
        headers: dict[str, str] = {}
        if healthcheck.token:
            headers["Authorization"] = f"bearer {healthcheck.token}"
        method = healthcheck.method.upper()
        with httpx.Client(timeout=healthcheck.request_timeout_sec, trust_env=False) as client:
            response = client.request(method, url, headers=headers)
        return response.status_code in healthcheck.expected_statuses

    def _collect_text_paths(
        self,
        container_id: str,
        paths: Sequence[str],
        *,
        sanitize: bool,
    ) -> dict[str, str]:
        collected: dict[str, str] = {}
        for path in paths:
            text = self._read_text(container_id, path)
            if not text.strip():
                continue
            collected[path] = _sanitize_text(text) if sanitize else text
        return collected

    def _read_text(self, container_id: str, path: str) -> str:
        try:
            result = self._runtime.exec(
                container_id,
                ["/bin/sh", "-c", f"test -f {shlex.quote(path)} && cat {shlex.quote(path)} || true"],
                timeout=self._require_spec().request_timeout,
                check=False,
            )
        except Exception:
            return ""
        return result.stdout if result.returncode == 0 else ""

    def _logs(self, container_id: str) -> str:
        if not container_id:
            return ""
        try:
            return self._runtime.logs(container_id, tail=400).stdout
        except Exception:
            return ""

    def _runtime_error(
        self,
        spec: PodmanAgentSpec,
        *,
        stage: str,
        message: str,
        exc: Exception | None = None,
        container_id: str = "",
        command: str = "",
        port_output: str = "",
    ) -> PodmanAgentRuntimeError:
        resolved_container = container_id or self._container_id
        if not port_output and resolved_container and spec.exposed_port is not None:
            try:
                port_output = self._runtime.port(
                    resolved_container,
                    spec.exposed_port,
                    timeout=spec.startup_timeout,
                ).stdout
            except Exception:
                port_output = ""
        payload = {
            "stage": stage,
            "adapter_name": spec.adapter_name,
            "container_id": resolved_container,
            "command": command or spec.run_command,
            "logs": self._logs(resolved_container),
            "port_output": port_output,
            "metadata": self._metadata(spec, resolved_container, self._api_base),
        }
        if isinstance(exc, PodmanError):
            payload["podman_result"] = {
                "argv": list(exc.result.redacted_argv),
                "returncode": exc.result.returncode,
                "stdout": exc.result.stdout,
                "stderr": exc.result.stderr,
            }
        return PodmanAgentRuntimeError(message, payload=payload)

    def _metadata(self, spec: PodmanAgentSpec, container_id: str, api_base: str) -> dict[str, Any]:
        metadata = {
            "container_engine": "podman",
            "runtime_container_id": container_id,
            "container_id": container_id,
            "runtime_image": spec.image,
            "image": spec.image,
            "runtime_adapter": spec.adapter_name,
            "adapter_name": spec.adapter_name,
            "published_api_base": api_base,
            "api_base": api_base,
            "process_id": self._process_id,
            "runtime_config_digest": _spec_digest(spec),
            "request_timeout": spec.request_timeout,
            "startup_timeout": spec.startup_timeout,
            "cleanup_timeout": spec.cleanup_timeout,
            "runtime_preflight_outputs": list(self._preflight_outputs),
        }
        metadata.update(self._runtime_identity)
        metadata.update(_redact_secret_fields(dict(spec.metadata)))
        return metadata

    def _require_spec(self) -> PodmanAgentSpec:
        if self._spec is None:
            raise RuntimeError("PodmanAgentRuntime has not been started")
        return self._spec


def _spec_digest(spec: PodmanAgentSpec) -> str:
    safe = {
        "adapter_name": spec.adapter_name,
        "image": spec.image,
        "workdir": spec.workdir,
        "exposed_port": spec.exposed_port,
        "api_base_suffix": spec.api_base_suffix,
        "artifact_paths": list(spec.artifact_paths),
        "safe_config_paths": list(spec.safe_config_paths),
        "metadata": _redact_secret_fields(dict(spec.metadata)),
    }
    encoded = json.dumps(safe, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _host_network_port(spec: PodmanAgentSpec) -> int | None:
    if str(spec.network or "").strip() != "host" or spec.exposed_port is None:
        return None
    try:
        return int(spec.exposed_port)
    except (TypeError, ValueError):
        return None


def _host_listener_pids(port: int) -> list[int]:
    inodes = _listening_socket_inodes(port)
    if not inodes:
        return []
    pids: list[int] = []
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        fd_dir = entry / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        for fd in fds:
            try:
                target = os.readlink(fd)
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
            if target.startswith("socket:[") and target[8:-1] in inodes:
                pids.append(int(entry.name))
                break
    return sorted(set(pids))


def _listening_socket_inodes(port: int) -> set[str]:
    target_port = f"{int(port):04X}"
    inodes: set[str] = set()
    for path in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()[1:]
        except (FileNotFoundError, PermissionError):
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10:
                continue
            local_address = fields[1]
            state = fields[3]
            inode = fields[9]
            if state != "0A":
                continue
            _, _, local_port = local_address.rpartition(":")
            if local_port.upper() == target_port:
                inodes.add(inode)
    return inodes


def _looks_like_agent_process(pid: int, spec: PodmanAgentSpec) -> bool:
    try:
        raw_cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        return False
    cmdline = raw_cmdline.replace(b"\x00", b" ").decode("utf-8", errors="replace").lower()
    marker = str(spec.adapter_name or "").split("-", 1)[0].strip().lower()
    if marker and marker in cmdline:
        return True
    try:
        run_tokens = shlex.split(str(spec.run_command or ""))
    except ValueError:
        run_tokens = str(spec.run_command or "").split()
    for token in run_tokens:
        name = Path(token).name.lower()
        if len(name) >= 5 and name in cmdline:
            return True
    return False


def _terminate_container_process_tree(container_id: str, *, include_supervisors: bool) -> None:
    """Terminate host processes that are provably owned by one Podman container.

    Host-network agent gateways can keep listening after a normal ``podman rm``
    path if rootless Podman leaves a conmon/container sidecar orphan. The
    conservative anchor is the exact container id in the conmon command line;
    only descendants of that process tree are signalled, and conmon itself is
    killed only in the final post-rm cleanup pass.
    """

    cid = str(container_id or "").strip()
    if len(cid) < 12:
        return
    proc_rows = _proc_rows()
    supervisor_pids = [
        pid
        for pid, (_ppid, cmdline) in proc_rows.items()
        if cid in cmdline and "conmon" in Path(cmdline.split(" ", 1)[0]).name
    ]
    if not supervisor_pids:
        return
    target_pids = _descendant_pids(proc_rows, supervisor_pids)
    if include_supervisors:
        target_pids.extend(supervisor_pids)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in sorted(set(target_pids), reverse=True):
            if pid == os.getpid():
                continue
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                continue
            except PermissionError:
                continue
        if sig == signal.SIGTERM:
            time.sleep(0.5)


def _proc_rows() -> dict[int, tuple[int, str]]:
    # These supplemental conmon checks describe the local Linux engine host.
    # macOS clients use a VM; its processes are owned through Podman stop/rm,
    # not a client-side /proc tree. Do not mask transport errors on Linux.
    if sys.platform != "linux":
        return {}
    rows: dict[int, tuple[int, str]] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="replace")
            cmdline_bytes = (entry / "cmdline").read_bytes()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        try:
            ppid = int(stat.rsplit(") ", 1)[1].split()[1])
        except (IndexError, ValueError):
            continue
        cmdline = cmdline_bytes.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        rows[pid] = (ppid, cmdline)
    return rows


def _descendant_pids(
    proc_rows: Mapping[int, tuple[int, str]],
    root_pids: Sequence[int],
) -> list[int]:
    children: dict[int, list[int]] = {}
    for pid, (ppid, _cmdline) in proc_rows.items():
        children.setdefault(ppid, []).append(pid)
    descendants: list[int] = []
    stack = list(root_pids)
    seen = set(stack)
    while stack:
        parent = stack.pop()
        for child in children.get(parent, []):
            if child in seen:
                continue
            seen.add(child)
            descendants.append(child)
            stack.append(child)
    return descendants


def _redact_secret_fields(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            normalized = str(key).strip().lower().replace("-", "_")
            if (
                normalized in _SECRET_FIELD_NAMES
                or normalized.endswith("_api_key")
                or normalized.endswith("_token")
            ):
                redacted[key] = "REDACTED"
            else:
                redacted[key] = _redact_secret_fields(item)
        return redacted
    if isinstance(value, list):
        return [_redact_secret_fields(item) for item in value]
    return value


def _sanitize_text(raw_text: str) -> str:
    try:
        parsed = json.loads(raw_text)
    except Exception:
        return raw_text
    return json.dumps(_redact_secret_fields(parsed), indent=2, ensure_ascii=False)
