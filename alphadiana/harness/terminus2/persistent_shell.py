"""Owned persistent shell for the Harbor-free Terminus 2 loop."""

from __future__ import annotations

import queue
import subprocess
import threading
import time
import uuid
from pathlib import Path


class PersistentShell:
    """Exchange bounded command batches with one persistent container shell."""

    _READ_CHUNK = 0.02

    def __init__(
        self,
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout: float,
        interrupt_command: list[str] | None = None,
    ):
        if not argv or not all(isinstance(value, str) and value for value in argv):
            raise ValueError("persistent shell requires a nonempty argv")
        if timeout <= 0:
            raise ValueError("persistent shell timeout must be positive")
        self._timeout = float(timeout)
        self._interrupt_command = interrupt_command
        self._process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        if self._process.stdin is None or self._process.stdout is None:
            raise RuntimeError("persistent shell pipes were not created")
        self._output: queue.Queue[str] = queue.Queue()
        self._stopped = threading.Event()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    @classmethod
    def for_container(
        cls,
        engine: str,
        container_id: str,
        *,
        cwd: Path,
        env: dict[str, str],
        timeout: float,
    ):
        if engine not in {"docker", "podman"} or not container_id:
            raise ValueError("persistent shell requires a Docker or Podman container")
        pid_file = f"/tmp/diana-terminus-shell-{uuid.uuid4().hex}.pid"
        return cls(
            [
                engine,
                "exec",
                "-i",
                container_id,
                "bash",
                "--noprofile",
                "--norc",
                "-c",
                f"echo $$ > {pid_file}; exec bash --noprofile --norc",
            ],
            cwd=cwd,
            env=env,
            timeout=timeout,
            interrupt_command=[
                engine,
                "exec",
                container_id,
                "sh",
                "-c",
                (
                    f"if test -r {pid_file}; then "
                    f'pkill -TERM -P "$(cat {pid_file})" || true; fi'
                ),
            ],
        )

    def _read(self):
        try:
            while not self._stopped.is_set():
                chunk = self._process.stdout.read(1)
                if not chunk:
                    break
                self._output.put(chunk)
        finally:
            self._output.put("")

    def _drain(self) -> str:
        chunks = []
        while True:
            try:
                chunk = self._output.get_nowait()
            except queue.Empty:
                break
            if not chunk:
                break
            chunks.append(chunk)
        return "".join(chunks)

    def run(self, keystrokes: str, *, duration: float = 1.0) -> str:
        if not isinstance(keystrokes, str):
            raise TypeError("Terminus keystrokes must be text")
        if duration < 0:
            raise ValueError("Terminus command duration must be nonnegative")
        control = {"C-c": "\x03", "C-d": "\x04"}
        payload = control.get(keystrokes.strip(), keystrokes)
        self._process.stdin.write(payload)
        self._process.stdin.flush()
        if payload in {"\x03", "\x04"} or not payload.endswith(("\n", "\r")):
            deadline = time.monotonic() + min(float(duration), self._timeout)
            while time.monotonic() < deadline and self._process.poll() is None:
                time.sleep(self._READ_CHUNK)
            return self._drain()
        marker = f"__DIANA_TERMINUS_{uuid.uuid4().hex}__"
        self._process.stdin.write(f"printf '\\n{marker}\\n'\n")
        self._process.stdin.flush()
        chunks = []
        # Terminus duration is the requested observation interval, not a hard
        # command deadline. Wait for the shell marker up to the configured
        # command timeout so ordinary commands that outlive a short model
        # estimate still return their output instead of aborting the rollout.
        deadline = time.monotonic() + self._timeout
        while time.monotonic() < deadline:
            try:
                chunk = self._output.get(timeout=self._READ_CHUNK)
            except queue.Empty:
                if self._process.poll() is not None:
                    break
                continue
            if not chunk:
                break
            chunks.append(chunk)
            text = "".join(chunks)
            if marker in text:
                return text.split(marker, 1)[0].strip("\r\n")
        try:
            if self._interrupt_command is not None:
                subprocess.run(
                    self._interrupt_command,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
            self._process.stdin.write("\x03")
            self._process.stdin.flush()
            stop_deadline = time.monotonic() + 2
            while time.monotonic() < stop_deadline:
                try:
                    self._output.get(timeout=self._READ_CHUNK)
                except queue.Empty:
                    if self._process.poll() is not None:
                        break
                    continue
        except (BrokenPipeError, OSError):
            pass
        raise TimeoutError(f"Terminal command exceeded {self._timeout}s")

    def close(self) -> None:
        self._stopped.set()
        if self._process.poll() is None:
            try:
                self._process.stdin.write("exit\n")
                self._process.stdin.flush()
                self._process.wait(timeout=2)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                self._process.terminate()
                try:
                    self._process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._process.kill()
        self._reader.join(timeout=2)


__all__ = ["PersistentShell"]
