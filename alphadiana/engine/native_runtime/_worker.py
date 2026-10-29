"""Private JSON-line worker; its entire process and every response are untrusted."""

import contextlib
import importlib
import importlib.util
import json
import os
import resource
import socket
import sys
from collections import deque
from pathlib import Path


def _convert(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError("Candidate result must be JSON serializable")


def _fragment(text, budget, *, tail=False):
    """Bound the JSON-escaped representation, including non-ASCII messages."""
    low, high = 0, min(len(text), budget)
    while low < high:
        length = (low + high + 1) // 2
        part = text[len(text) - length :] if tail else text[:length]
        if len(json.dumps(part, ensure_ascii=True)) <= budget:
            low = length
        else:
            high = length - 1
    return text[len(text) - low :] if tail else text[:low]


def _exception_diagnostic(exc):
    """Private bounded evidence: class, message ends, and locations, never locals."""
    try:
        message = str(exc)
    except BaseException:
        message = "<exception message unavailable>"
    head = _fragment(message, 320)
    tail = _fragment(message[len(head) :], 320, tail=True)
    frames = deque(maxlen=4)
    traceback = exc.__traceback__
    while traceback is not None:
        code = traceback.tb_frame.f_code
        frames.append(
            {
                "file": _fragment(code.co_filename, 96, tail=True),
                "line": traceback.tb_lineno,
                "function": _fragment(code.co_name, 40),
            }
        )
        traceback = traceback.tb_next
    # The escaped string budgets leave room for keys and four frame locations,
    # keeping the entire private diagnostic below the proxy's 2000-char bound.
    return json.dumps(
        {
            "exception_type": _fragment(type(exc).__name__, 96),
            "message_head": head,
            "message_tail": tail,
            "message_omitted_chars": len(message) - len(head) - len(tail),
            "frames": list(frames),
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )


def _default_dispatch(candidate, request):
    function = request["function"]
    if not isinstance(function, str) or any(
        not part.isidentifier() or part.startswith("_") for part in function.split(".")
    ):
        raise ValueError("Candidate function must be a public dotted name")
    target = candidate
    for part in function.split("."):
        if isinstance(target, type):
            target = target()
        target = getattr(target, part)
    return target(*request.get("args", []), **request.get("kwargs", {}))


def _verify_linux_boundary():
    """A static interpreter must not silently ignore the constructor guard."""
    try:
        child = os.fork()
    except PermissionError:
        pass
    else:
        if child == 0:
            os._exit(0)
        os.waitpid(child, 0)
        raise RuntimeError("Linux process isolation was not established")
    try:
        connection = socket.socket()
    except PermissionError:
        pass
    else:
        connection.close()
        raise RuntimeError("Linux network isolation was not established")
    try:
        os.kill(os.getppid(), 0)
    except PermissionError:
        pass
    else:
        raise RuntimeError("Linux parent-process isolation was not established")


def main():
    # No candidate/helper import occurs until its controller durably records us.
    # If that controller dies before registration, stdin EOF exits harmlessly.
    if sys.stdin.readline(64) != '{"start":true}\n':
        return
    site_packages, dispatch_module, file_bytes = sys.argv[1:]
    sys.path[:0] = json.loads(site_packages)
    sys.path.insert(0, str(Path.cwd()))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(file_bytes), int(file_bytes)))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    output = sys.stdout
    try:
        with contextlib.redirect_stdout(sys.stderr):
            if sys.platform == "linux":
                _verify_linux_boundary()
            dispatch = (
                importlib.import_module(dispatch_module).dispatch
                if dispatch_module
                else _default_dispatch
            )
    except BaseException as exc:
        output.write(
            json.dumps(
                {"ready": False, "kind": "runtime", "error": _exception_diagnostic(exc)}
            )
            + "\n"
        )
        output.flush()
        return
    try:
        with contextlib.redirect_stdout(sys.stderr):
            spec = importlib.util.spec_from_file_location("candidate", "candidate.py")
            candidate = importlib.util.module_from_spec(spec)
            sys.modules["candidate"] = candidate
            spec.loader.exec_module(candidate)
        output.write(json.dumps({"ready": True}) + "\n")
        output.flush()
    except BaseException as exc:
        output.write(
            json.dumps(
                {
                    "ready": False,
                    "kind": "candidate",
                    "error": _exception_diagnostic(exc),
                }
            )
            + "\n"
        )
        output.flush()
        return
    for line in sys.stdin:
        request = json.loads(line)
        try:
            with contextlib.redirect_stdout(sys.stderr):
                value = dispatch(candidate, request["request"])
            response = {"id": request["id"], "value": value, "error": None}
            encoded = json.dumps(response, default=_convert, allow_nan=False)
        except BaseException as exc:
            encoded = json.dumps(
                {
                    "id": request["id"],
                    "value": None,
                    "error": _exception_diagnostic(exc),
                }
            )
        output.write(encoded + "\n")
        output.flush()


if __name__ == "__main__":
    main()
