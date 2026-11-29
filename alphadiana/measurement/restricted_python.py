"""Entrypoint for the evaluator-owned no-network Python tool container.

The file is mounted read-only into a fresh rootless Podman container.  The
container receives the judge-visible request over stdin; no source workspace,
Podman socket, credentials, or host directory is mounted into it.
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import sys
import traceback


class _BoundedText:
    """Bound Python-level output before it reaches the container pipe."""

    def __init__(self, limit: int = 20_000) -> None:
        self.limit = limit
        self._parts: list[str] = []
        self._size = 0
        self.truncated = False

    def write(self, value: str) -> int:
        if not isinstance(value, str):
            value = str(value)
        remaining = self.limit - self._size
        if remaining <= 0:
            self.truncated = True
            return len(value)
        if len(value) > remaining:
            self._parts.append(value[:remaining])
            self._size += remaining
            self.truncated = True
        else:
            self._parts.append(value)
            self._size += len(value)
        return len(value)

    def flush(self) -> None:
        return None

    def getvalue(self) -> str:
        return "".join(self._parts)


def _set_cpu_limit() -> None:
    """Apply a non-increasable CPU limit before loading candidate code."""

    raw = os.environ.get("ALPHAHEBE_CPU_SECONDS", "")
    try:
        seconds = max(1, int(raw))
    except ValueError:
        return
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))


def _jsonable(value: object) -> object:
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError):
        return repr(value)
    return value


def main() -> int:
    try:
        _set_cpu_limit()
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or set(payload) != {"code", "context"}:
            raise ValueError("python tool request requires code and context")
        code = payload["code"]
        context = payload["context"]
        if not isinstance(code, str) or not code.strip():
            raise ValueError("python tool code must be non-empty")
        if not isinstance(context, dict):
            raise ValueError("python tool context must be an object")

        # These names intentionally contain only the allowlisted, solver-visible
        # judgment request.  In particular, there is no ``ground_truth`` or
        # scorer metadata in this namespace.
        namespace = {
            "__name__": "__measurement_tool__",
            "request": context,
            "task": context.get("problem"),
            "answer": context.get("solver_final_answer"),
            "trajectory": context.get("solver_trajectory", []),
            "answer_type": context.get("answer_type"),
            "attachments": context.get("attachment_refs", []),
        }
        captured = _BoundedText()
        with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
            exec(compile(code, "<measurement-python>", "exec"), namespace, namespace)
        result = {
            "ok": True,
            "result": _jsonable(namespace.get("result")),
            "output": captured.getvalue(),
            "output_truncated": captured.truncated,
        }
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as exc:  # pragma: no cover - exercised in the container
        # Return a bounded, type-only diagnostic.  The model needs to know that
        # its snippet failed, while host paths and private exception payloads
        # must not become judge evidence.
        diagnostic = {
            "ok": False,
            "error": "python_execution_error",
            "exception_type": type(exc).__name__,
            "output": "",
        }
        try:
            print(json.dumps(diagnostic, allow_nan=False))
        except Exception:
            traceback.print_exc(file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
