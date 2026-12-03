"""TB2 task containers: workspace protocol, verifier execution, and retained snapshots.

Agents and official replay share this resource lifecycle without importing each other.
"""

from __future__ import annotations

import hashlib
import logging
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from alphadiana.benchmarks.base import BenchmarkTask
from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphacore.execution.container_runtime.proxy_env import podman_proxy_env

logger = logging.getLogger(__name__)
_SAFE_CONTAINER_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_PODMAN_START_TIMEOUT_SEC = int(os.environ.get("PODMAN_TB2_START_TIMEOUT_SEC", "180"))
_PODMAN_START_ATTEMPTS = int(os.environ.get("PODMAN_TB2_START_ATTEMPTS", "3"))


def _proxy_bypass_hosts_from_urls(*urls: str) -> list[str]:
    hosts: list[str] = []
    for raw_url in urls:
        value = str(raw_url or "").strip()
        if not value:
            continue
        parsed = urlsplit(value)
        host = parsed.hostname
        if host and host not in hosts:
            hosts.append(host)
    return hosts


AGENT_GUIDANCE = """# Terminal Bench 2 Workspace

This workspace controls a running terminal-bench-2 task container.

Rules:
- Use only `./tb2-exec`, `./tb2-copy-from`, and `./tb2-copy-to` while solving.
- `./tb2-test` is available only for manual debugging; do not call it during normal solving.
- Do not call `docker` directly.
- Do not stop, replace, or recreate the task container.
- Read `TASK.md` for the task details.
- Read `TASK_HINTS.md` too if it exists.
- After you copy the final output back into the container, stop and let the harness run the verifier.
"""


@dataclass
class TerminalBench2RuntimeContext:
    task: BenchmarkTask
    docker_image: str
    container_id: str
    logs_dir: Path
    workdir: Path
    helper_paths: dict[str, Path]
    _tempdir: tempfile.TemporaryDirectory[str] = field(repr=False)
    container_engine: str = "docker"

    def cleanup(self) -> None:
        self._tempdir.cleanup()

    def retain_workspace(self) -> Path:
        """Move failure evidence beyond the temporary directory's finalizer."""
        original = self.workdir
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        destination = self.logs_dir / f"failed-cleanup-workspace-{uuid4().hex}"
        shutil.move(str(original), destination)
        self.workdir = destination
        self.helper_paths = {
            name: destination / path.relative_to(original)
            for name, path in self.helper_paths.items()
        }
        return destination


@dataclass
class LocalCommandResult:
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0


@dataclass
class VerifierResult:
    test_output: str
    reward: str | None
    status: str
    reward_path: str
    verifier_output_path: str


class TerminalBench2ContainerMixin:
    """Container lifecycle shared by task execution and official verifier replay."""

    def _setup_container_config(self, config: dict) -> None:
        self._retain_verifier_snapshot = bool(
            config.get("retain_verifier_snapshot", False)
        )
        self._timeout_sec = int(config.get("timeout_sec", 300))
        self._test_timeout_sec = int(config.get("test_timeout_sec", 120))
        # A100 official task-image startup exceeded the original 60s deadline.
        self._docker_start_timeout_sec = int(
            config.get("docker_start_timeout_sec", 180)
        )
        if self._docker_start_timeout_sec <= 0:
            raise ValueError("docker_start_timeout_sec must be positive")
        self._logs_base_dir = (
            Path(config.get("logs_base_dir", "/tmp/tb2_logs")).expanduser().resolve()
        )
        self._container_engine = (
            str(config.get("container_engine", "docker") or "docker").strip().lower()
        )
        if self._container_engine not in {"docker", "podman"}:
            raise ValueError(
                "terminal_bench2 agent.config.container_engine must be one of docker, podman"
            )
        verifier_tools = config.get("verifier_tools_dir")
        self._verifier_tools_dir = (
            Path(verifier_tools).expanduser().resolve()
            if isinstance(verifier_tools, str) and verifier_tools.strip()
            else None
        )
        if (
            self._verifier_tools_dir is not None
            and not self._verifier_tools_dir.is_dir()
        ):
            raise ValueError("terminal_bench2 verifier_tools_dir must be a directory")
        injected_podman = config.get("podman_runtime")
        self._podman = injected_podman if injected_podman is not None else PodmanCLI()
        self._podman_proxy_host_alias = str(
            config.get("podman_proxy_host_alias", "host.containers.internal")
            or "host.containers.internal"
        ).strip()
        self._podman_network = (
            str(config["podman_network"] or "").strip()
            if "podman_network" in config
            else None
        )
        self._docker_host_alias = str(
            config.get("docker_host_alias", "host.docker.internal")
            or "host.docker.internal"
        ).strip()
        forward_proxy_env = config.get(
            "forward_proxy_env", config.get("podman_forward_proxy_env", True)
        )
        if isinstance(forward_proxy_env, str):
            self._forward_proxy_env = forward_proxy_env.strip().lower() not in {
                "0",
                "false",
                "no",
                "off",
            }
        else:
            self._forward_proxy_env = bool(forward_proxy_env)

    def _container_reachable_url(self, value: str) -> str:
        """Rewrite a host-loopback URL for a Docker task container."""
        if self._container_engine != "docker":
            return value
        parsed = urlsplit(str(value or "").strip())
        if parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            return value
        port = f":{parsed.port}" if parsed.port is not None else ""
        return urlunsplit(
            (
                parsed.scheme,
                f"{self._docker_host_alias}{port}",
                parsed.path,
                parsed.query,
                parsed.fragment,
            )
        )

    def _setup_controller_config(
        self,
        config: dict,
        *,
        default_mode: str = "host",
        default_image: str = "",
    ) -> None:
        self._controller_mode = str(
            config.get("controller_mode", default_mode) or default_mode
        ).strip()
        self._controller_image = str(
            config.get("controller_image", default_image) or default_image
        ).strip()
        self._unsafe_network_host = bool(config.get("unsafe_network_host", False))
        explicit_network = str(config.get("controller_network", "") or "").strip()
        self._controller_network = explicit_network or (
            "host" if self._unsafe_network_host else ""
        )
        self._mount_docker_socket = bool(
            config.get(
                "mount_docker_socket",
                config.get("controller_mount_docker_socket", False),
            )
        )
        if self._controller_network == "host":
            logger.warning(
                "terminal_bench2: unsafe_network_host=True; controller container has full host network access"
            )
        if self._mount_docker_socket:
            logger.warning(
                "terminal_bench2: mount_docker_socket=True; controller container can access the host Docker socket"
            )

    def _logs_dir_for_task(self, task: BenchmarkTask) -> Path:
        sample_index = task.metadata.get("sample_index", 0)
        execution_id = str(task.metadata.get("execution_id", "") or "")
        log_suffix = f"{task.task_id}_s{sample_index}"
        if execution_id:
            log_suffix += f"_{execution_id[:8]}"
        logs_dir = self._logs_base_dir / log_suffix
        logs_dir.mkdir(parents=True, exist_ok=True)
        return logs_dir

    def _cleanup_logs_dir(self, logs_dir: Path) -> None:
        shutil.rmtree(logs_dir, ignore_errors=True)

    def _resolve_docker_image(self, task: BenchmarkTask) -> str:
        docker_image = str(task.metadata.get("docker_image", "") or "").strip()
        if not docker_image:
            raise ValueError(
                f"Task {task.task_id} missing 'docker_image' in metadata. "
                "Ensure TerminalBench2Benchmark populated task.metadata correctly."
            )
        return docker_image

    def _start_container(
        self, docker_image: str, logs_dir: Path, task: BenchmarkTask
    ) -> str:
        task_dir = task.metadata.get("task_dir", "")
        tests_host_dir = str(Path(task_dir) / "tests") if task_dir else ""

        volumes = [f"{logs_dir}:/logs"]
        if tests_host_dir and Path(tests_host_dir).is_dir():
            volumes.append(f"{tests_host_dir}:/tests:ro")
        if self._verifier_tools_dir is not None:
            volumes.append(f"{self._verifier_tools_dir}:/root/.local/bin:ro")

        if self._container_engine == "podman":
            network = (
                self._podman.host_loopback_network()
                if self._podman_network is None
                else self._podman_network or None
            )
            logger.info(
                "Task %s — starting Podman container: %s", task.task_id, docker_image
            )
            container_env: dict[str, str] = {}
            if self._forward_proxy_env:
                no_proxy_hosts = _proxy_bypass_hosts_from_urls(
                    str(getattr(self, "_api_base", "") or ""),
                    os.environ.get("OPENAI_BASE_URL", ""),
                    os.environ.get("OPENAI_API_BASE", ""),
                    os.environ.get("CUSTOM_API_BASE", ""),
                )
                container_env = podman_proxy_env(
                    os.environ,
                    host_alias=self._podman_proxy_host_alias,
                    no_proxy_hosts=no_proxy_hosts,
                )
            container_name = self._podman_container_name(task)
            container_id = ""
            last_error: PodmanError | None = None
            attempts = max(1, _PODMAN_START_ATTEMPTS)
            timeout = max(60, _PODMAN_START_TIMEOUT_SEC)
            for attempt in range(1, attempts + 1):
                try:
                    result = self._podman.run(
                        docker_image,
                        detach=True,
                        remove=True,
                        user="0:0",
                        network=network,
                        volumes=volumes,
                        env=container_env,
                        entrypoint="/bin/sh",
                        # Task images are pre-pulled and checked by the controller.
                        # Podman 3.4 may otherwise retry a flaky registry even when
                        # the requested image already exists in local storage.
                        extra_args=[
                            "--pull=never",
                            "--http-proxy=false",
                            "--name",
                            container_name,
                        ],
                        command=["-lc", "sleep infinity"],
                        timeout=timeout,
                    )
                    container_id = result.stdout.strip()
                    break
                except PodmanError as exc:
                    last_error = exc
                    container_id = self._find_podman_container_id(container_name)
                    if container_id:
                        logger.warning(
                            "Task %s — recovered Podman container %s after start error: %s",
                            task.task_id,
                            container_id[:12],
                            exc,
                        )
                        break
                    if attempt >= attempts:
                        break
                    logger.warning(
                        "Task %s — Podman container start failed on attempt %d/%d: %s",
                        task.task_id,
                        attempt,
                        attempts,
                        exc,
                    )
                    time.sleep(min(attempt, 5))
            if not container_id:
                if last_error is not None:
                    raise last_error
                raise RuntimeError(
                    f"Podman container start produced no container ID for task {task.task_id}"
                )
            # First exec on a freshly-started container occasionally takes
            # several seconds under podman + slirp4netns/host-network setup
            # contention. Give it a generous window and retry once on a
            # transient timeout; the container is already known to be up.
            mkdir_attempts = 2
            mkdir_timeout = 30
            last_mkdir_error: PodmanError | None = None
            for mkdir_attempt in range(1, mkdir_attempts + 1):
                try:
                    self._podman.exec(
                        container_id,
                        ["mkdir", "-p", "/logs/verifier"],
                        user="0:0",
                        timeout=mkdir_timeout,
                        check=False,
                    )
                    last_mkdir_error = None
                    break
                except PodmanError as mkdir_exc:
                    last_mkdir_error = mkdir_exc
                    logger.warning(
                        "Task %s — mkdir /logs/verifier attempt %d/%d failed on container %s: %s",
                        task.task_id,
                        mkdir_attempt,
                        mkdir_attempts,
                        container_id[:12],
                        mkdir_exc,
                    )
                    if mkdir_attempt < mkdir_attempts:
                        time.sleep(2)
            if last_mkdir_error is not None:
                raise last_mkdir_error
            return container_id

        cidfile = logs_dir / f"container-{uuid4().hex}.cid"
        cmd = [
            "docker",
            "run",
            "--cidfile",
            str(cidfile),
            "-d",
            "--rm",
            "--add-host",
            f"{self._docker_host_alias}:host-gateway",
            "--entrypoint",
            "/bin/sh",
            "-v",
            f"{logs_dir}:/logs",
        ]
        if tests_host_dir and Path(tests_host_dir).is_dir():
            cmd += ["-v", f"{tests_host_dir}:/tests:ro"]
        if self._forward_proxy_env:
            no_proxy_hosts = _proxy_bypass_hosts_from_urls(
                str(getattr(self, "_api_base", "") or ""),
                os.environ.get("OPENAI_BASE_URL", ""),
                os.environ.get("OPENAI_API_BASE", ""),
                os.environ.get("CUSTOM_API_BASE", ""),
            )
            for key, value in podman_proxy_env(
                os.environ,
                host_alias=self._docker_host_alias,
                no_proxy_hosts=no_proxy_hosts,
            ).items():
                cmd += ["-e", f"{key}={value}"]
        cmd += [docker_image, "-lc", "sleep infinity"]

        logger.info("Task %s — starting container: %s", task.task_id, docker_image)
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self._docker_start_timeout_sec,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"docker run failed for task {task.task_id} "
                    f"(image: {docker_image}): {result.stderr.strip()}\n"
                    f"Pre-pull the image with: docker pull {docker_image}"
                )
            container_id = result.stdout.strip()
            if not container_id:
                raise RuntimeError(
                    f"docker run produced no container ID for task {task.task_id}"
                )
            subprocess.run(
                ["docker", "exec", container_id, "mkdir", "-p", "/logs/verifier"],
                capture_output=True,
                timeout=10,
            )
        except BaseException:
            # Docker writes the ID before starting. A timed-out CLI can leave
            # the daemon's container alive; only this invocation's ID is owned.
            if cidfile.is_file():
                owned_id = cidfile.read_text().strip()
                if re.fullmatch(r"[0-9a-f]{64}", owned_id):
                    try:
                        subprocess.run(
                            ["docker", "rm", "-f", owned_id],
                            capture_output=True,
                            timeout=30,
                        )
                    except Exception as exc:
                        logger.warning(
                            "Task %s — failed startup cleanup for %s: %s",
                            task.task_id,
                            owned_id,
                            exc,
                        )
            raise
        return container_id

    def _podman_container_name(self, task: BenchmarkTask) -> str:
        sample = str(task.metadata.get("sample_index", "0") or "0")
        execution_id = str(task.metadata.get("execution_id", "") or "")[:12]
        raw_name = f"alphadiana-{task.task_id}-s{sample}-{execution_id}"
        name = _SAFE_CONTAINER_NAME_RE.sub("-", raw_name).strip("-").lower()
        return name[:120] or "alphadiana-tb2-task"

    def _find_podman_container_id(self, container_name: str) -> str:
        try:
            result = self._podman.inspect(container_name, timeout=30, check=False)
        except PodmanError:
            return ""
        if not result.ok:
            return ""
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            return ""
        if isinstance(payload, dict):
            records = [payload]
        elif isinstance(payload, list):
            records = [item for item in payload if isinstance(item, dict)]
        else:
            records = []
        for item in records:
            container_id = str(item.get("Id") or "").strip()
            state = item.get("State") if isinstance(item.get("State"), dict) else {}
            running = state.get("Running")
            status = str(state.get("Status") or "").strip().lower()
            if container_id and (running is True or status == "running"):
                return container_id
        return ""

    def _prepare_runtime(
        self,
        task: BenchmarkTask,
        *,
        temp_prefix: str = "tb2-runtime-",
        prompt_text: str = "",
        agent_guidance: str = AGENT_GUIDANCE,
    ) -> TerminalBench2RuntimeContext:
        docker_image = self._resolve_docker_image(task)
        logs_dir = self._logs_dir_for_task(task)
        tempdir = tempfile.TemporaryDirectory(prefix=temp_prefix)
        try:
            container_id = self._start_container(docker_image, logs_dir, task)
        except BaseException:
            try:
                tempdir.cleanup()
            except OSError:
                logger.exception(
                    "Task %s — failed to clean temp runtime after start error",
                    task.task_id,
                )
            raise

        runtime = TerminalBench2RuntimeContext(
            task=task,
            docker_image=docker_image,
            container_id=container_id,
            logs_dir=logs_dir,
            workdir=Path(tempdir.name),
            helper_paths={},
            container_engine=self._container_engine,
            _tempdir=tempdir,
        )
        try:
            self._bootstrap_workspace_files(runtime.workdir, container_id, task)
            runtime.helper_paths = self._write_helper_scripts(
                runtime.workdir,
                container_id,
                task,
                prompt_text=prompt_text,
                agent_guidance=agent_guidance,
                task_note=self._task_runtime_note(task, runtime.workdir),
            )
        except BaseException:
            try:
                self._cleanup_runtime(runtime)
            except Exception:
                logger.exception(
                    "Task %s — failed to clean runtime after setup error", task.task_id
                )
            raise
        return runtime

    def _cleanup_runtime(self, runtime: TerminalBench2RuntimeContext) -> None:
        try:
            self._stop_container(runtime.container_id, runtime.task.task_id)
        except Exception:
            retained = runtime.retain_workspace()
            logger.warning(
                "Task %s — retained failed cleanup workspace: %s",
                runtime.task.task_id,
                retained,
            )
            raise
        try:
            runtime.cleanup()
        except Exception as exc:
            logger.warning(
                "Task %s — failed to clean temp runtime %s: %s",
                runtime.task.task_id,
                runtime.workdir,
                exc,
            )

    def _write_helper_scripts(
        self,
        workdir: Path,
        container_id: str,
        task: BenchmarkTask,
        *,
        prompt_text: str = "",
        agent_guidance: str = AGENT_GUIDANCE,
        task_note: str = "",
    ) -> dict[str, Path]:
        quoted_container = shlex.quote(container_id)
        container_engine = getattr(self, "_container_engine", "docker")
        runtime_pythonpath = shlex.quote(str(Path(__file__).resolve().parents[3]))
        runtime_python = shlex.quote(sys.executable or "python3")
        runtime_env = f'export PYTHONPATH={runtime_pythonpath}:"${{PYTHONPATH:-}}"'
        if container_engine == "podman":
            exec_command = (
                f"{runtime_env}\n"
                f"exec {runtime_python} -m alphadiana.harness.sandboxes.container_runtime.task_cli "
                f'exec {quoted_container} bash -lc "$*"'
            )
            copy_from_command = (
                f"{runtime_env}\n"
                f"exec {runtime_python} -m alphadiana.harness.sandboxes.container_runtime.task_cli "
                f'cp {quoted_container}:"$1" "$2"'
            )
            copy_to_command = (
                f"{runtime_env}\n"
                f"exec {runtime_python} -m alphadiana.harness.sandboxes.container_runtime.task_cli "
                f'cp "$1" {quoted_container}:"$2"'
            )
            test_command = (
                f"{runtime_env}\n"
                f"exec {runtime_python} -m alphadiana.harness.sandboxes.container_runtime.task_cli "
                f"exec {quoted_container} bash /tests/test.sh"
            )
        else:
            exec_command = f'docker exec {quoted_container} bash -lc "$*"'
            copy_from_command = f'docker cp {quoted_container}:"$1" "$2"'
            copy_to_command = f'docker cp "$1" {quoted_container}:"$2"'
            test_command = f"docker exec {quoted_container} bash /tests/test.sh"
        helper_paths = {
            "task": workdir / "TASK.md",
            "prompt": workdir / "PROMPT.txt",
            "agents": workdir / "AGENTS.md",
            "task_hints": workdir / "TASK_HINTS.md",
            "exec": workdir / "tb2-exec",
            "copy_from": workdir / "tb2-copy-from",
            "copy_to": workdir / "tb2-copy-to",
            "test": workdir / "tb2-test",
        }
        task_text = task.problem
        if task_note:
            task_text = (
                f"{task.problem.rstrip()}\n\n--- Task Hints ---\n{task_note.rstrip()}\n"
            )
        helper_paths["task"].write_text(task_text, encoding="utf-8")
        if task_note:
            helper_paths["task_hints"].write_text(
                task_note.rstrip() + "\n", encoding="utf-8"
            )
        helper_paths["exec"].write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    exec_command,
                ]
            ),
            encoding="utf-8",
        )
        helper_paths["copy_from"].write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    copy_from_command,
                ]
            ),
            encoding="utf-8",
        )
        helper_paths["copy_to"].write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    copy_to_command,
                ]
            ),
            encoding="utf-8",
        )
        helper_paths["test"].write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    test_command,
                ]
            ),
            encoding="utf-8",
        )
        for key in ("exec", "copy_from", "copy_to", "test"):
            os.chmod(helper_paths[key], 0o755)
        if prompt_text:
            helper_paths["prompt"].write_text(prompt_text, encoding="utf-8")
        if agent_guidance:
            helper_paths["agents"].write_text(agent_guidance, encoding="utf-8")
        return helper_paths

    def _disable_test_helper(self, helper_paths: dict[str, Path]) -> None:
        test_helper = helper_paths.get("test")
        if test_helper is None:
            return
        test_helper.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    "echo 'tb2-test is disabled for native agents. Stop after copying outputs; the harness will run verification.'",
                    "exit 0",
                ]
            ),
            encoding="utf-8",
        )
        os.chmod(test_helper, 0o755)

    def _task_runtime_note(
        self, task: BenchmarkTask, workdir: Path | None = None
    ) -> str:
        task_dir_name = Path(str(task.metadata.get("task_dir", "") or "")).name
        if task.task_id != "tb2_db-wal-recovery" and task_dir_name != "db-wal-recovery":
            return ""

        lines = [
            "Task-specific guidance:",
            "- Initial workspace copies of `/app/main.db` and `/app/main.db-wal` should be available under `./bootstrap/app/`.",
            "- Untouched backups should be available under `./bootstrap/original/`. If your working WAL copy disappears after local inspection, restore it from there instead of re-touching the live container.",
            "- Prefer working from the local copies first. Opening `/app/main.db` in default read-write mode can mutate or remove the live WAL sidecar before you recover it.",
            '- If you must inspect the live database before recovery, prefer `sqlite3 "file:/app/main.db?mode=ro" ...`.',
            "- Produce `recovered.json` in the workspace and copy it back with `./tb2-copy-to recovered.json /app/recovered.json`.",
        ]
        if workdir is not None:
            snapshot_lines: list[str] = []
            for prefix in ("app", "original"):
                snapshot_dir = workdir / "bootstrap" / prefix
                for name in ("main.db", "main.db-wal"):
                    path = snapshot_dir / name
                    if path.exists():
                        snapshot_lines.append(
                            f"- Workspace snapshot ready: `./bootstrap/{prefix}/{name}`"
                        )
            if snapshot_lines:
                lines.extend(["", "Initial workspace state:"])
                lines.extend(snapshot_lines)
        return "\n".join(lines)

    def _bootstrap_workspace_files(
        self,
        workdir: Path,
        container_id: str,
        task: BenchmarkTask,
    ) -> None:
        task_dir_name = Path(str(task.metadata.get("task_dir", "") or "")).name
        if task.task_id != "tb2_db-wal-recovery" and task_dir_name != "db-wal-recovery":
            return

        snapshot_dir = workdir / "bootstrap" / "app"
        original_dir = workdir / "bootstrap" / "original"
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        original_dir.mkdir(parents=True, exist_ok=True)
        for remote_path, local_name in (
            ("/app/main.db", "main.db"),
            ("/app/main.db-wal", "main.db-wal"),
        ):
            snapshot_path = snapshot_dir / local_name
            if getattr(self, "_container_engine", "docker") == "podman":
                result = self._podman.cp(
                    f"{container_id}:{remote_path}",
                    str(snapshot_path),
                    timeout=20,
                    check=False,
                )
            else:
                result = subprocess.run(
                    [
                        "docker",
                        "cp",
                        f"{container_id}:{remote_path}",
                        str(snapshot_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
            if result.returncode != 0:
                logger.warning(
                    "Task %s — failed to snapshot %s into workspace bootstrap: %s",
                    task.task_id,
                    remote_path,
                    result.stderr.strip(),
                )
                continue
            shutil.copy2(snapshot_path, original_dir / local_name)

    def _run_local_process(
        self,
        cmd: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout_sec: int,
        progress_paths: list[Path] | None = None,
        idle_timeout_sec: int | None = None,
    ) -> LocalCommandResult:
        process: subprocess.Popen[str] | None = None
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
                env=env,
                cwd=cwd,
                start_new_session=True,
            )
            if not progress_paths or idle_timeout_sec is None or idle_timeout_sec <= 0:
                stdout, stderr = process.communicate(timeout=timeout_sec)
                return LocalCommandResult(
                    stdout=stdout,
                    stderr=stderr,
                    returncode=int(process.returncode or 0),
                )
            start_time = time.monotonic()
            last_progress = start_time
            last_progress_mtime = self._latest_progress_mtime(progress_paths)
            while True:
                if process.poll() is not None:
                    stdout, stderr = process.communicate()
                    return LocalCommandResult(
                        stdout=stdout,
                        stderr=stderr,
                        returncode=int(process.returncode or 0),
                    )
                now = time.monotonic()
                if now - start_time > timeout_sec:
                    raise subprocess.TimeoutExpired(cmd, timeout_sec)
                current_progress_mtime = self._latest_progress_mtime(progress_paths)
                if current_progress_mtime is not None and (
                    last_progress_mtime is None
                    or current_progress_mtime > last_progress_mtime + 1e-6
                ):
                    last_progress = now
                    last_progress_mtime = current_progress_mtime
                if now - last_progress > idle_timeout_sec:
                    raise subprocess.TimeoutExpired(
                        cmd,
                        timeout=idle_timeout_sec,
                    )
                time.sleep(1)
        except subprocess.TimeoutExpired:
            stdout = ""
            timeout_label = timeout_sec
            if idle_timeout_sec is not None and idle_timeout_sec > 0:
                timeout_label = idle_timeout_sec
            stderr = f"Timeout after {timeout_label}s"
            if process is not None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    stdout, timed_out_stderr = process.communicate(timeout=5)
                    stderr = timed_out_stderr or stderr
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    stdout, timed_out_stderr = process.communicate()
                    stderr = timed_out_stderr or stderr
                except ProcessLookupError:
                    stdout, timed_out_stderr = process.communicate()
                    stderr = timed_out_stderr or stderr
            return LocalCommandResult(stdout=stdout, stderr=stderr, returncode=-1)
        except OSError as exc:
            return LocalCommandResult(stdout="", stderr=str(exc), returncode=127)

    @staticmethod
    def _latest_progress_mtime(paths: list[Path]) -> float | None:
        latest: float | None = None
        for path in paths:
            if not path.exists():
                continue
            candidates: list[Path] = []
            if path.is_file():
                candidates.append(path)
            else:
                candidates.extend(p for p in path.rglob("*") if p.is_file())
            for candidate in candidates:
                try:
                    candidate_mtime = candidate.stat().st_mtime
                except OSError:
                    continue
                if latest is None or candidate_mtime > latest:
                    latest = candidate_mtime
        return latest

    def _run_controller_process(
        self,
        cmd: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout_sec: int,
        progress_paths: list[Path] | None = None,
        idle_timeout_sec: int | None = None,
    ) -> LocalCommandResult:
        controller_mode = getattr(self, "_controller_mode", "host")
        if controller_mode not in {"docker", "podman"}:
            return self._run_local_process(
                cmd,
                cwd=cwd,
                env=env,
                timeout_sec=timeout_sec,
                progress_paths=progress_paths,
                idle_timeout_sec=idle_timeout_sec,
            )

        image = str(getattr(self, "_controller_image", "") or "").strip()
        if not image:
            return LocalCommandResult(
                stdout="",
                stderr=f"controller_mode={controller_mode} requires controller_image",
                returncode=2,
            )

        controller_env = dict(env)
        controller_username = (
            str(os.environ.get("USER", "controller") or "controller").strip()
            or "controller"
        )
        controller_home = cwd / ".controller-home"
        controller_cache = cwd / ".controller-cache"
        controller_tmp = cwd / ".controller-tmp"
        container_home = Path("/home") / controller_username
        controller_home.mkdir(parents=True, exist_ok=True)
        controller_cache.mkdir(parents=True, exist_ok=True)
        controller_tmp.mkdir(parents=True, exist_ok=True)
        controller_env.setdefault("HOME", str(container_home))
        controller_env.setdefault("USER", controller_username)
        controller_env.setdefault("LOGNAME", controller_username)
        controller_env.setdefault("XDG_CACHE_HOME", str(controller_cache))
        controller_env.setdefault("TMPDIR", str(controller_tmp))
        controller_env.setdefault("TMP", controller_env["TMPDIR"])
        controller_env.setdefault("TEMP", controller_env["TMPDIR"])

        network = str(getattr(self, "_controller_network", "") or "").strip()
        if controller_mode == "podman":
            extra_args = ["--init"]
            volumes = [f"{cwd}:{cwd}", f"{controller_home}:{container_home}"]
            try:
                result = self._podman.run(
                    image,
                    remove=True,
                    user=f"{os.getuid()}:{os.getgid()}",
                    network=network or None,
                    volumes=volumes,
                    workdir=str(cwd),
                    env=controller_env,
                    entrypoint="/bin/bash",
                    command=["-lc", shlex.join(cmd)],
                    extra_args=extra_args,
                    timeout=timeout_sec,
                )
                return LocalCommandResult(
                    stdout=result.stdout,
                    stderr=result.stderr,
                    returncode=result.returncode,
                )
            except PodmanError as exc:
                return LocalCommandResult(
                    stdout=exc.result.stdout,
                    stderr=exc.result.stderr or str(exc),
                    returncode=exc.result.returncode,
                )

        docker_cmd = ["docker", "run", "--rm", "--init"]
        docker_cmd.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
        if network:
            docker_cmd.extend(["--network", network])
        if getattr(self, "_mount_docker_socket", False):
            try:
                socket_gid = os.stat("/var/run/docker.sock").st_gid
            except OSError:
                socket_gid = None
            if socket_gid is not None:
                docker_cmd.extend(["--group-add", str(socket_gid)])
            docker_cmd.extend(["-v", "/var/run/docker.sock:/var/run/docker.sock"])
        docker_cmd.extend(
            [
                "-v",
                f"{cwd}:{cwd}",
                "-v",
                f"{controller_home}:{container_home}",
                "-w",
                str(cwd),
            ]
        )
        for key, value in sorted(controller_env.items()):
            docker_cmd.extend(["-e", f"{key}={value}"])
        docker_cmd.extend(["--entrypoint", "/bin/bash", image, "-lc", shlex.join(cmd)])

        host_env = os.environ.copy()
        return self._run_local_process(
            docker_cmd,
            cwd=cwd,
            env=host_env,
            timeout_sec=timeout_sec,
            progress_paths=progress_paths,
            idle_timeout_sec=idle_timeout_sec,
        )

    def _exec_local_command(
        self,
        workdir: Path,
        cmd: str,
        timeout_sec: int | None = None,
    ) -> str:
        timeout = timeout_sec if timeout_sec is not None else self._timeout_sec
        try:
            result = subprocess.run(
                ["bash", "-lc", cmd],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=workdir,
            )
            output = result.stdout
            if result.stderr:
                output += result.stderr
            return output.strip()
        except subprocess.TimeoutExpired:
            logger.warning(
                "Local helper command timed out after %ds: %s", timeout, cmd[:100]
            )
            return f"[TIMEOUT after {timeout}s]"
        except Exception as exc:
            logger.warning("Local helper command failed: %s", exc)
            return f"[ERROR: {exc}]"

    def _exec_command(
        self, container_id: str, cmd: str, timeout_sec: int | None = None
    ) -> str:
        timeout = timeout_sec if timeout_sec is not None else self._timeout_sec
        if getattr(self, "_container_engine", "docker") == "podman":
            try:
                result = self._podman.exec(
                    container_id,
                    ["bash", "-c", cmd],
                    user="0:0",
                    timeout=timeout,
                    check=False,
                )
                output = result.stdout
                if result.stderr:
                    output += result.stderr
                return output.strip()
            except PodmanError as exc:
                return f"[ERROR: {exc}]"
        exec_cmd = ["docker", "exec", container_id, "bash", "-c", cmd]
        try:
            result = subprocess.run(
                exec_cmd, capture_output=True, text=True, timeout=timeout
            )
            output = result.stdout
            if result.stderr:
                output += result.stderr
            return output.strip()
        except subprocess.TimeoutExpired:
            logger.warning("Command timed out after %ds: %s", timeout, cmd[:100])
            return f"[TIMEOUT after {timeout}s]"
        except Exception as exc:
            logger.warning("Command exec error: %s", exc)
            return f"[ERROR: {exc}]"

    def _run_tests(self, container_id: str, timeout_sec: int | None = None) -> str:
        timeout = timeout_sec if timeout_sec is not None else self._test_timeout_sec
        if getattr(self, "_container_engine", "docker") == "podman":
            try:
                result = self._podman.exec(
                    container_id,
                    ["bash", "/tests/test.sh"],
                    user="0:0",
                    timeout=timeout,
                    check=False,
                )
                output = result.stdout
                if result.stderr:
                    output += result.stderr
                return output.strip()
            except PodmanError as exc:
                if exc.result.returncode == 124:
                    logger.warning("tests/test.sh timed out after %ds", timeout)
                    return f"[TIMEOUT after {timeout}s]"
                logger.warning("tests/test.sh exec error: %s", exc)
                return f"[ERROR: {exc}]"
        exec_cmd = ["docker", "exec", container_id, "bash", "/tests/test.sh"]
        try:
            result = subprocess.run(
                exec_cmd, capture_output=True, text=True, timeout=timeout
            )
            output = result.stdout
            if result.stderr:
                output += result.stderr
            return output.strip()
        except subprocess.TimeoutExpired:
            logger.warning("tests/test.sh timed out after %ds", timeout)
            return f"[TIMEOUT after {timeout}s]"
        except Exception as exc:
            logger.warning("tests/test.sh exec error: %s", exc)
            return f"[ERROR: {exc}]"

    def _verifier_results_ready(
        self, runtime: TerminalBench2RuntimeContext, test_output: str
    ) -> bool:
        """Reject dependency failures and require the official script's report."""
        if re.search(
            r"(?m)^(?:/usr/local/bin/uvx: line \d+: python3: command not found|"
            r"/usr/bin/python3: No module named (?:pip|ensurepip))$",
            test_output,
        ):
            return False
        task_dir = runtime.task.metadata.get("task_dir")
        if not task_dir:
            return True
        script = Path(task_dir) / "tests/test.sh"
        if (
            not script.is_file()
            or "--ctrf /logs/verifier/ctrf.json" not in script.read_text()
        ):
            return True
        try:
            report = json.loads((runtime.logs_dir / "verifier/ctrf.json").read_text())
            count = report["results"]["summary"]["tests"]
            return type(count) is int and count > 0
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _run_verifier_and_read_reward(
        self,
        runtime: TerminalBench2RuntimeContext,
        *,
        timeout_sec: int | None = None,
    ) -> VerifierResult:
        if (
            getattr(self, "_retain_verifier_snapshot", False)
            and "verifier_snapshot" not in runtime.task.metadata
        ):
            runtime.task.metadata["verifier_snapshot"] = capture_snapshot(self, runtime)
        reward_path = self._verifier_reward_path(runtime.logs_dir)
        verifier_output_path = reward_path.parent
        saved_output_path = runtime.logs_dir / "verifier-test-output.txt"
        existing_reward = self._read_reward_if_exists(
            runtime.logs_dir, runtime.task.task_id
        )
        if existing_reward is not None:
            saved_output = (
                saved_output_path.read_text() if saved_output_path.is_file() else ""
            )
            results_ready = self._verifier_results_ready(runtime, saved_output)
            return VerifierResult(
                test_output=saved_output or "[reused existing verifier reward.txt]",
                reward=existing_reward if results_ready else None,
                status="ok" if results_ready else "bootstrap_error",
                reward_path=str(reward_path),
                verifier_output_path=str(verifier_output_path),
            )

        running_verifier, probe_status = self._probe_running_verifier(
            runtime.container_id
        )
        if running_verifier:
            wait_timeout = (
                timeout_sec if timeout_sec is not None else self._test_timeout_sec
            )
            reused_output, reused_reward, reused_status = (
                self._wait_for_existing_verifier(
                    runtime,
                    timeout_sec=wait_timeout,
                )
            )
            if reused_reward is not None:
                saved_output = (
                    saved_output_path.read_text()
                    if saved_output_path.is_file()
                    else reused_output
                )
                results_ready = self._verifier_results_ready(runtime, saved_output)
                return VerifierResult(
                    test_output=saved_output,
                    reward=reused_reward if results_ready else None,
                    status="ok" if results_ready else "bootstrap_error",
                    reward_path=str(reward_path),
                    verifier_output_path=str(verifier_output_path),
                )
            if reused_status == "skipped_duplicate":
                return VerifierResult(
                    test_output=reused_output,
                    reward=None,
                    status="skipped_duplicate",
                    reward_path=str(reward_path),
                    verifier_output_path=str(verifier_output_path),
                )

        test_output = self._run_tests(runtime.container_id, timeout_sec)
        # The container may create /logs/verifier as root. The host owns logs_dir.
        saved_output_path.write_text(test_output, encoding="utf-8")
        reward = self._read_reward_if_exists(runtime.logs_dir, runtime.task.task_id)
        if not self._verifier_results_ready(runtime, test_output):
            status, reward = "bootstrap_error", None
        elif reward is not None:
            status = "ok"
        elif "[TIMEOUT" in test_output:
            reward = "0"
            status = "timeout"
        elif probe_status == "probe_error":
            reward = "0"
            status = "probe_error"
        else:
            reward = "0"
            status = "missing_reward"
        return VerifierResult(
            test_output=test_output,
            reward=reward,
            status=status,
            reward_path=str(reward_path),
            verifier_output_path=str(verifier_output_path),
        )

    @staticmethod
    def _collect_text_artifacts(files: dict[str, Path]) -> dict[str, str]:
        artifacts: dict[str, str] = {}
        for name, path in files.items():
            if not path.exists() or path.is_dir():
                continue
            artifacts[name] = path.read_text(encoding="utf-8", errors="replace")
        return artifacts

    def _build_metadata(
        self,
        runtime: TerminalBench2RuntimeContext,
        *,
        reward: str | None,
        rounds_used: int = 0,
        runner: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        metadata = {
            "docker_image": runtime.docker_image,
            "container_engine": runtime.container_engine,
            "container_id": runtime.container_id,
            "category": runtime.task.metadata.get("category", ""),
            "difficulty": runtime.task.metadata.get("difficulty", ""),
            "reward": reward,
            "rounds_used": rounds_used,
            "runner": runner,
            "reward_path": str(self._verifier_reward_path(runtime.logs_dir)),
            "verifier_output_path": str(runtime.logs_dir / "verifier"),
            "test_timeout_sec": self._test_timeout_sec,
        }
        if runtime.container_engine == "podman":
            metadata["sandbox_backend"] = "podman"
        if extra:
            metadata.update(extra)
        return metadata

    @staticmethod
    def _verifier_reward_path(logs_dir: Path) -> Path:
        return logs_dir / "verifier" / "reward.txt"

    def _read_reward_if_exists(self, logs_dir: Path, task_id: str) -> str | None:
        reward_path = self._verifier_reward_path(logs_dir)
        if not reward_path.exists():
            return None
        try:
            return reward_path.read_text(encoding="utf-8").strip()
        except Exception as exc:
            logger.warning("Task %s — failed to read reward.txt: %s", task_id, exc)
            return None

    def _probe_running_verifier(self, container_id: str) -> tuple[bool, str]:
        probe = r"""
me="$$"
for pid in /proc/[0-9]*; do
  [ "${pid##*/}" = "$me" ] && continue
  [ -r "$pid/cmdline" ] || continue
  cmd="$(tr '\0' ' ' < "$pid/cmdline" 2>/dev/null || true)"
  case "$cmd" in
    *"/tests/test.sh"*) exit 0 ;;
  esac
done
exit 1
""".strip()
        try:
            if getattr(self, "_container_engine", "docker") == "podman":
                result = self._podman.exec(
                    container_id,
                    ["bash", "-lc", probe],
                    user="0:0",
                    timeout=10,
                    check=False,
                )
            else:
                result = subprocess.run(
                    ["docker", "exec", container_id, "bash", "-lc", probe],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
        except subprocess.TimeoutExpired:
            logger.warning(
                "Verifier probe timed out for container %s", container_id[:12]
            )
            return False, "probe_error"
        except Exception as exc:
            logger.warning(
                "Verifier probe failed for container %s: %s", container_id[:12], exc
            )
            return False, "probe_error"
        if result.returncode == 0:
            return True, "ok"
        if result.returncode == 1:
            return False, "ok"
        logger.warning(
            "Verifier probe exited with %d for container %s: %s",
            result.returncode,
            container_id[:12],
            result.stderr.strip(),
        )
        return False, "probe_error"

    def _has_running_verifier(self, container_id: str) -> bool:
        running, _ = self._probe_running_verifier(container_id)
        return running

    def _wait_for_existing_verifier(
        self,
        runtime: TerminalBench2RuntimeContext,
        *,
        timeout_sec: int,
    ) -> tuple[str, str | None, str]:
        deadline = time.time() + max(timeout_sec, 1)
        final_status = "ok"
        while time.time() < deadline:
            reward = self._read_reward_if_exists(runtime.logs_dir, runtime.task.task_id)
            if reward is not None:
                return "[reused reward.txt from existing verifier]", reward, "ok"
            running, probe_status = self._probe_running_verifier(runtime.container_id)
            final_status = probe_status
            if not running:
                break
            time.sleep(1)

        reward = self._read_reward_if_exists(runtime.logs_dir, runtime.task.task_id)
        if reward is not None:
            return "[reused reward.txt from existing verifier after wait]", reward, "ok"
        running, probe_status = self._probe_running_verifier(runtime.container_id)
        final_status = probe_status
        if running:
            logger.warning(
                "Task %s — existing verifier still running after %ds; "
                "skipping duplicate verifier run",
                runtime.task.task_id,
                timeout_sec,
            )
            return (
                f"[skipped duplicate verifier run after waiting {timeout_sec}s "
                "for an existing verifier]",
                None,
                "skipped_duplicate",
            )
        return "", None, final_status

    def _stop_container(self, container_id: str, task_id: str) -> None:
        try:
            if getattr(self, "_container_engine", "docker") == "podman":
                self._podman.stop(
                    container_id, stop_timeout=10, timeout=120, check=False
                )
                removed = self._podman.rm(
                    container_id, force=True, timeout=120, check=False
                )
                deadline = time.monotonic() + 120
                while True:
                    remaining_seconds = deadline - time.monotonic()
                    if remaining_seconds <= 0:
                        raise RuntimeError(
                            f"Owned Podman container {container_id} remains: "
                            f"{removed.stderr}"
                        )
                    probe = self._podman.inspect(
                        container_id,
                        timeout=min(30, remaining_seconds),
                        check=False,
                    )
                    if not probe.ok:
                        return
                    time.sleep(0.25)
            try:
                stopped = subprocess.run(
                    ["docker", "stop", container_id],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if stopped.returncode:
                    logger.warning(
                        "Task %s — Docker stop failed: %s", task_id, stopped.stderr
                    )
            except (OSError, subprocess.TimeoutExpired) as exc:
                logger.warning("Task %s — Docker stop failed: %s", task_id, exc)
            # --rm teardown may still be in progress when Docker stop returns.
            removed = subprocess.run(
                ["docker", "rm", "--force", container_id],
                capture_output=True,
                text=True,
                timeout=120,
            )
            deadline = time.monotonic() + 120
            while True:
                remaining_seconds = deadline - time.monotonic()
                if remaining_seconds <= 0:
                    raise RuntimeError(
                        f"Owned Docker container {container_id} remains: {removed.stderr}"
                    )
                remaining = subprocess.run(
                    [
                        "docker",
                        "ps",
                        "-aq",
                        "--no-trunc",
                        "--filter",
                        f"id={container_id}",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=min(30, remaining_seconds),
                )
                if not remaining.stdout.strip():
                    return
                removing = (
                    removed.returncode == 0
                    or "is already in progress" in removed.stderr
                )
                remaining_seconds = deadline - time.monotonic()
                if not removing or remaining_seconds <= 0:
                    raise RuntimeError(
                        f"Owned Docker container {container_id} remains: {removed.stderr}"
                    )
                time.sleep(min(0.2, remaining_seconds))
        except Exception as exc:
            logger.warning(
                "Task %s — failed to stop container %s: %s",
                task_id,
                container_id[:12],
                exc,
            )
            if getattr(self, "_container_engine", "docker") == "docker":
                raise


def verifier_digest(task_dir: str) -> str:
    tests = Path(task_dir) / "tests"
    if not tests.is_dir():
        raise ValueError(f"Missing verifier tests: {tests}")
    digest = hashlib.sha256()
    for path in sorted(tests.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Verifier symlinks are not supported for replay: {path}")
        if path.is_file():
            digest.update(str(path.relative_to(tests)).encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _snapshot_image_id(value: str, *, engine: str) -> str:
    """Read an immutable ID, including Docker 29's known stdout notice."""
    notice = (
        "Flag --pause has been deprecated, and enabled by default. "
        "Use --no-pause to disable pausing during commit."
    )
    if not isinstance(value, str):
        raise ValueError("Invalid snapshot image identity")
    identity = value.strip()
    if engine == "docker" and identity.startswith(notice + "\n"):
        identity = identity[len(notice) + 1 :]
    if not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", identity):
        raise ValueError("Invalid snapshot image identity")
    return identity


def capture_snapshot(owner, runtime) -> dict:
    tests_hash = verifier_digest(runtime.task.metadata.get("task_dir", ""))
    if runtime.container_engine == "podman":
        result = owner._podman.commit(runtime.container_id)
    else:
        result = subprocess.run(
            ["docker", "commit", "--pause=true", runtime.container_id],
            capture_output=True,
            text=True,
            check=True,
            timeout=600,
        )
    image_id = _snapshot_image_id(result.stdout, engine=runtime.container_engine)
    return {
        "schema_version": 1,
        "image_id": image_id,
        "engine": runtime.container_engine,
        "verifier_sha256": tests_hash,
        "task_id": runtime.task.task_id,
        "captured_before_verification": True,
    }
