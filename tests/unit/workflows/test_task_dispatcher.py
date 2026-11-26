"""Cancellation stops ordinary retries and queued work before callback entry."""

import threading
from concurrent.futures import as_completed, wait
from types import SimpleNamespace

from alphadiana.workflows import task_dispatcher


def test_cancel_during_ordinary_retry_wait_stops_second_attempt(monkeypatch):
    cancel = threading.Event()
    attempts = []

    def cancel_during_wait(_):
        cancel.set()
        return True

    def solve(task):
        attempts.append(task.task_id)
        if len(attempts) == 1:
            raise ConnectionError("fixture retry")
        return {"answer": 2}

    monkeypatch.setattr(cancel, "wait", cancel_during_wait)
    monkeypatch.setattr(task_dispatcher.time, "sleep", cancel_during_wait)
    dispatcher = task_dispatcher.TaskDispatcher(cancel_event=cancel, task_retries=1)
    outcome = dispatcher.dispatch([SimpleNamespace(task_id="one")], solve)

    assert attempts == ["one"]
    assert len(outcome) == 1
    assert outcome[0]["success"] is False
    assert outcome[0]["error"] == "Attempt cancelled during retry wait"


def test_cancel_before_queued_callback_prevents_new_attempt(monkeypatch):
    cancel = threading.Event()
    drain = threading.Event()
    started = {name: threading.Event() for name in ("first", "second")}
    attempts = []

    def solve(task):
        attempts.append(task.task_id)
        if task.task_id in started:
            started[task.task_id].set()
            assert drain.wait(timeout=5)
        return {"answer": 2}

    def observe_after_cancellation(futures):
        assert all(event.wait(timeout=5) for event in started.values())
        cancel.set()
        drain.set()
        _, pending = wait(futures, timeout=5)
        assert not pending
        return as_completed(futures)

    monkeypatch.setattr(task_dispatcher, "as_completed", observe_after_cancellation)
    dispatcher = task_dispatcher.TaskDispatcher(max_concurrent=2, cancel_event=cancel)
    tasks = [SimpleNamespace(task_id=name) for name in ("first", "second", "queued")]
    dispatcher.dispatch(tasks, solve)

    assert sorted(attempts) == ["first", "second"]
