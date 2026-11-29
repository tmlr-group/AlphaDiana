"""Live observation cannot change canonical stdout, errors or input bytes."""

import io
import json
import os
import subprocess
import sys
import threading

import pytest

from alphadiana.harness._native.deploy.bridge import validate_pi_progress_logging
from alphadiana.harness._native.deploy.pi_progress import (
    PREFIX,
    PiProgress,
    run_pi_with_progress,
)


def run(script, *, input="", timeout=5):
    return run_pi_with_progress(
        [sys.executable, "-X", "utf8", "-c", script],
        input=input,
        env=os.environ.copy(),
        cwd=None,
        timeout=timeout,
    )


def records(text):
    return [
        json.loads(line[len(PREFIX) :])
        for line in text.splitlines()
        if line.startswith(PREFIX)
    ]


@pytest.mark.parametrize("timeout", [None, 5])
def test_live_before_exit_and_exact_input_output(tmp_path, monkeypatch, timeout):
    seen = threading.Event()
    release = tmp_path / "release"

    class Sink(io.StringIO):
        def write(self, text):
            result = super().write(text)
            if '"kind": "thinking"' in text:
                seen.set()
            return result

    sink = Sink()
    monkeypatch.setattr(sys, "stderr", sink)
    data = "context\u2028" * 30000
    event = (
        json.dumps(
            {
                "type": "message_update",
                "assistantMessageEvent": {
                    "type": "thinking_delta",
                    "delta": "Check the naïve algorithm",
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )
    script = (
        "import sys,time,pathlib; data=sys.stdin.read(); "
        f"sys.stdout.write({event!a}); sys.stdout.flush(); "
        f"p=pathlib.Path({str(release)!a})\n"
        "while not p.exists(): time.sleep(.02)\n"
        "sys.stdout.write(data); sys.stderr.write('original diagnostic')"
    )
    results, errors = [], []

    def worker():
        try:
            results.append(run(script, input=data, timeout=timeout))
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        assert seen.wait(4), "No progress until process exit"
        assert thread.is_alive()
    finally:
        release.touch()
        thread.join(6)
    assert not thread.is_alive() and not errors
    assert results[0].stdout == event + data
    assert results[0].stderr == "original diagnostic"
    assert records(sink.getvalue())[0]["delta"] == "Check the naïve algorithm"


def test_projection_separates_thoughts_tools_and_visible_text():
    sink = io.StringIO()
    observer = PiProgress(sink)
    events = [
        {"type": "turn_start"},
        {
            "type": "message_update",
            "assistantMessageEvent": {"type": "thinking_delta", "delta": "Analyze"},
        },
        {
            "type": "tool_execution_start",
            "toolName": "bash",
            "toolCallId": "a",
            "args": {"secret": "do not project arguments"},
        },
        {
            "type": "tool_execution_end",
            "toolName": "bash",
            "toolCallId": "a",
            "isError": True,
        },
        {
            "type": "message_update",
            "assistantMessageEvent": {
                "type": "text_delta",
                "delta": "```cpp\nint main() {}\n```",
            },
        },
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "stopReason": "stop",
                "content": [{"type": "text", "text": "code"}],
            },
        },
    ]
    raw = ("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n").encode()
    for byte in raw:
        observer.feed(bytes([byte]))
    rows = records(sink.getvalue())
    assert [r["kind"] for r in rows] == [
        "turn_start",
        "thinking",
        "tool_execution_start",
        "tool_execution_end",
        "assistant_text",
        "assistant_end",
    ]
    assert rows[-1]["has_text"] and not rows[-1]["has_tools"]
    assert rows[3]["is_error"]
    assert "secret" not in sink.getvalue()
    assert "source_accepted" not in sink.getvalue()


def test_reasoning_only_is_not_source():
    observer = PiProgress(io.StringIO())
    observer.project(
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "stopReason": "stop",
                "content": [{"type": "thinking", "thinking": "notes"}],
            },
        }
    )
    assert records(observer.sink.getvalue())[0]["has_text"] is False


def test_bounded_and_broken_observation_does_not_change_answer(monkeypatch):
    sink = io.StringIO()
    observer = PiProgress(sink, max_bytes=4096)
    for _ in range(100):
        observer.emit("thinking", delta="x" * 200)
    assert len(sink.getvalue().encode()) <= 4096
    assert records(sink.getvalue())[-1]["kind"] == "observation_truncated"
    observer.emit("assistant_end", has_text=True, stop_reason="stop")
    assert records(sink.getvalue())[-1]["kind"] == "assistant_end"
    sink.close()
    monkeypatch.setattr(sys, "stderr", sink)
    assert run("print('canonical answer')").stdout == "canonical answer\n"


@pytest.mark.parametrize(
    "code",
    [
        "import time; print('partial',flush=True); time.sleep(10)",
        "import sys; print('partial'); sys.exit(7)",
    ],
)
def test_errors_are_not_promoted_to_answers(code):
    expected = (
        subprocess.TimeoutExpired if "sleep" in code else subprocess.CalledProcessError
    )
    with pytest.raises(expected) as caught:
        run(code, timeout=0.4)
    assert (
        b"partial" in caught.value.output
        if isinstance(caught.value.output, bytes)
        else "partial" in caught.value.output
    )


@pytest.mark.parametrize("value", [None, 1, "true", {}, []])
def test_invalid_option(value):
    with pytest.raises(ValueError, match="progress_logging"):
        validate_pi_progress_logging({"progress_logging": value})


def test_process_runtime_rejected_instead_of_silent_nonlive_logging():
    with pytest.raises(ValueError, match="Podman"):
        validate_pi_progress_logging({"progress_logging": True, "runtime": "process"})
    assert validate_pi_progress_logging({}) is False


def test_oversized_or_invalid_event_is_only_an_observation_gap(monkeypatch):
    monkeypatch.setattr(
        "alphadiana.harness._native.deploy.pi_progress.MAX_EVENT_BYTES", 32
    )
    sink = io.StringIO()
    observer = PiProgress(sink)
    observer.feed(b"x" * 40)
    observer.feed(b'rest\nnot json\n{"type":"agent_end"}\n')
    assert [r["kind"] for r in records(sink.getvalue())] == [
        "event_omitted",
        "event_omitted",
        "agent_end",
    ]


def test_observer_read_failure_does_not_kill_canonical_process(monkeypatch):
    def unavailable(*_):
        raise OSError("fixture observation read failure")

    monkeypatch.setattr(os, "pread", unavailable)
    assert run("print('canonical')").stdout == "canonical\n"


def test_timeout_does_not_wait_for_descendant_stderr(tmp_path):
    release = tmp_path / "release-descendant"
    descendant = (
        f"import pathlib,time; p=pathlib.Path({str(release)!r})\n"
        "while not p.exists(): time.sleep(.01)\n"
    )
    script = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{descendant!r}], stdout=subprocess.DEVNULL); "
        "print('partial',flush=True); time.sleep(30)"
    )
    done = threading.Event()
    errors = []

    def worker():
        try:
            run(script, timeout=0.3)
        except BaseException as exc:
            errors.append(exc)
        finally:
            done.set()

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        finished = done.wait(1.5)
    finally:
        release.touch()
        thread.join(5)
    assert not thread.is_alive()
    assert finished, "Timeout waited for a descendant's inherited stderr pipe"
    assert len(errors) == 1 and isinstance(errors[0], subprocess.TimeoutExpired)


def test_phase_budget_has_explicit_timestamped_terminal_marker():
    sink = io.StringIO()
    observer = PiProgress(sink, max_bytes=4096)
    for _ in range(100):
        observer.emit("turn_start")
    rows = records(sink.getvalue())
    assert rows[-1]["kind"] == "observation_truncated"
    assert rows[-1]["scope"] == "all"
    assert all("sequence" in row and "time_unix" in row for row in rows)
    assert len(sink.getvalue().encode()) <= 4096
