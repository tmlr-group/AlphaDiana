"""Bounded, non-authoritative Pi observations; canonical stdout stays intact."""

from __future__ import annotations

import json
import locale
import os
import subprocess
import sys
import tempfile
import time

PREFIX = "DIANA_PI_PROGRESS "
MAX_LOG_BYTES = 8 * 1024 * 1024
MAX_EVENT_BYTES = 1024 * 1024


class PiProgress:
    """Project JSONL events, never cumulative partial messages or request inputs."""

    def __init__(self, sink=None, max_bytes=MAX_LOG_BYTES):
        self.sink = sys.stderr if sink is None else sink
        reserve = min(65536, max_bytes // 4)
        self.remaining = {"text": max_bytes - reserve, "phase": reserve}
        self.text_truncated = False
        self.sequence = 0
        self.pending = b""
        self.skipping = False
        self.disabled = False

    def emit(self, kind, **fields):
        if self.disabled:
            return
        budget = "text" if kind in {"thinking", "assistant_text"} else "phase"
        if budget == "text" and self.text_truncated:
            return
        self.sequence += 1
        row = {
            "sequence": self.sequence,
            "time_unix": time.time(),
            "kind": kind,
            **fields,
        }
        line = PREFIX + json.dumps(row, ensure_ascii=True) + "\n"
        size = len(line.encode())
        if size + 256 > self.remaining[budget]:
            if budget == "text":
                self.text_truncated = True
                self.emit("observation_truncated", scope="text")
                return
            line = (
                PREFIX
                + json.dumps(
                    {
                        "kind": "observation_truncated",
                        "scope": "all",
                        "sequence": self.sequence,
                        "time_unix": time.time(),
                    }
                )
                + "\n"
            )
            self.disabled = True
        self.remaining[budget] -= len(line.encode())
        try:
            self.sink.write(line)
            self.sink.flush()
        except (OSError, ValueError):
            # Losing an optional observation never accepts/rejects an answer.
            self.disabled = True

    def feed(self, data):
        if self.disabled:
            return
        self.pending += data
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            if self.skipping or len(line) > MAX_EVENT_BYTES:
                self.skipping = False
                self.emit("event_omitted", reason="event_size_limit")
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("Not an event object")
                self.project(event)
            except (ValueError, TypeError, AttributeError):
                self.emit("event_omitted", reason="invalid_event")
        if len(self.pending) > MAX_EVENT_BYTES:
            self.pending = b""
            self.skipping = True

    def project(self, event):
        kind = event.get("type")
        if kind in {"agent_start", "turn_start", "agent_end", "turn_end"}:
            self.emit(kind)
        elif kind == "message_update":
            update = event.get("assistantMessageEvent", {})
            category = {
                "thinking_delta": "thinking",
                "text_delta": "assistant_text",
            }.get(update.get("type"))
            delta = update.get("delta")
            if category and isinstance(delta, str) and delta:
                # Chunks are previews, not cumulative copies of the response.
                for offset in range(0, len(delta), 2048):
                    self.emit(category, delta=delta[offset : offset + 2048])
        elif kind in {"tool_execution_start", "tool_execution_end"}:
            fields = {
                "tool": str(event.get("toolName", ""))[:128],
                "tool_call_id": str(event.get("toolCallId", ""))[:128],
            }
            if kind == "tool_execution_end":
                fields["is_error"] = event.get("isError") is True
            self.emit(kind, **fields)
        elif kind == "message_end":
            message = event.get("message", {})
            if message.get("role") == "assistant":
                content = message.get("content", [])
                self.emit(
                    "assistant_end",
                    stop_reason=str(message.get("stopReason", ""))[:32],
                    has_text=any(
                        b.get("type") == "text" and bool(b.get("text", "").strip())
                        for b in content
                        if isinstance(b, dict)
                    ),
                    has_tools=any(
                        b.get("type") == "toolCall"
                        for b in content
                        if isinstance(b, dict)
                    ),
                )


def run_pi_with_progress(command, *, input, env, cwd, timeout, events_path=None):
    """Observe a private anonymous stdout file without moving its writer offset.

    stdin and stderr still use communicate(), including its supported continuation
    after TimeoutExpired. No reader competes with the canonical output consumer.
    """
    progress = PiProgress()
    encoding = locale.getpreferredencoding(False)
    # A named events file is the host-visible trace that survives a stopped run.
    with (
        open(events_path, "w+b") if events_path else tempfile.TemporaryFile()
    ) as output:
        with subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.PIPE,
            text=True,
            encoding=encoding,
            env=env,
            cwd=cwd,
        ) as child:
            deadline = None if timeout is None else time.monotonic() + timeout
            offset = 0

            def observe():
                nonlocal offset
                while not progress.disabled:
                    try:
                        data = os.pread(output.fileno(), 65536, offset)
                    except OSError:
                        progress.emit("observation_unavailable", reason="read_error")
                        progress.disabled = True
                        break
                    if not data:
                        break
                    offset += len(data)
                    progress.feed(data)

            def captured():
                # Only after the writer exits may the shared file offset move.
                output.seek(0)
                return output.read()

            try:
                first = True
                last_stderr = b""
                while True:
                    remaining = (
                        None if deadline is None else deadline - time.monotonic()
                    )
                    if remaining is not None and remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        _, stderr = child.communicate(
                            input=input if first else None,
                            timeout=min(0.2, remaining)
                            if remaining is not None
                            else 0.2,
                        )
                        observe()
                        break
                    except subprocess.TimeoutExpired as pending:
                        first = False
                        last_stderr = pending.stderr or b""
                        observe()
            except BaseException as exc:
                child.kill()
                # POSIX subprocess.run also waits only for the killed child:
                # descendants may still hold its stderr pipe open. Draining it
                # without a bound would turn a timeout into an indefinite wait.
                child.wait()
                observe()
                progress.emit(
                    "process_exit",
                    returncode=child.returncode,
                    reason="timeout"
                    if isinstance(exc, subprocess.TimeoutExpired)
                    else "cancelled",
                )
                if isinstance(exc, subprocess.TimeoutExpired):
                    exc.output = captured()
                    exc.stderr = last_stderr
                raise
            raw = captured()
    stdout = raw.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
    progress.emit("process_exit", returncode=child.returncode)
    result = subprocess.CompletedProcess(command, child.returncode, stdout, stderr)
    result.check_returncode()
    return result
