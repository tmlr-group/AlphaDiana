"""Recover truncated attach delivery from this invocation's private conmon spool.

This is a transport repair, not result salvage: the container must have completed
successfully and the existing response/schema/capture validation still runs.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path


def read_native_spool(path: Path) -> bytes:
    """Require a complete k8s-file stream, including its final stdout record."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or info.st_mode & 0o077
        ):
            raise ValueError("Unsafe native response spool")
        chunks, pending = [], False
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
        if pending or not chunks:
            raise ValueError("Incomplete native stdout stream")
    return b"".join(chunks)


def decode_native_response(result, runtime, name, execution_id, log_path=None):
    """Only a strict prefix of the owned, complete output may be recovered."""
    if getattr(result, "returncode", 0) != 0:
        raise ValueError("Native response recovery requires successful attach")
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
        or state.get("OOMKilled") is not False
        or container.get("RestartCount") != 0
    ):
        raise ValueError(
            "Native response recovery requires its owned successful execution"
        )
    data = read_native_spool(log_path)
    # subprocess text mode normalizes newlines; JSON payload newlines are escaped.
    text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith(result.stdout):
        raise ValueError("Native attach output is not a prefix of its spool")
    response = json.loads(text)
    if not isinstance(response, dict):
        raise ValueError("Malformed native response")
    details = response.setdefault("response_json", {})
    if not isinstance(details, dict):
        raise ValueError("Malformed native response metadata")
    details["transport_delivery"] = {
        "source": "owned_container_spool",
        "spool_sha256": hashlib.sha256(data).hexdigest(),
        "spool_bytes": len(data),
        "attach_stdout_chars": len(result.stdout),
        "resampled": False,
    }
    return response
