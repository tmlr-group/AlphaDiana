"""Bounded, recorded shutdown of a dispatch on SIGTERM/SIGINT.

Only agents that own external workers opt in (``terminates_on_signal``). While
such an agent dispatches in the main thread, the first SIGTERM or SIGINT stops
new work (the Runner's cancel event), asks the agent to stop its in-flight
workers (``begin_termination``), and lets each in-flight task finish through
the normal path, so its error record reaches the ResultStore. The signal is
then delivered again: SIGINT as ``KeyboardInterrupt``, SIGTERM as exit status
143 (or the previous handler). A watchdog ends the process after the agent's
``termination_bound_s`` even if a task never returns; a second signal ends it
at once.
"""

from __future__ import annotations

import os
import signal
import threading
from contextlib import contextmanager

_SIGNALS = (signal.SIGTERM, signal.SIGINT)


@contextmanager
def graceful_termination(agent, cancel_event: threading.Event):
    if not getattr(agent, "terminates_on_signal", False) or (
        threading.current_thread() is not threading.main_thread()
    ):
        yield
        return
    bound = float(agent.termination_bound_s)
    received: list[int] = []
    drained = threading.Event()

    def watchdog(signum: int) -> None:
        if not drained.wait(bound):
            os._exit(128 + signum)

    def handler(signum, frame) -> None:
        if received:
            os._exit(128 + signum)
        received.append(signum)
        cancel_event.set()
        threading.Thread(target=watchdog, args=(signum,), daemon=True).start()
        agent.begin_termination()  # signals workers only; never blocks

    previous = {signum: signal.signal(signum, handler) for signum in _SIGNALS}
    try:
        yield
    finally:
        drained.set()
        for signum, old in previous.items():
            signal.signal(signum, old)
    if received:
        signum = received[0]
        old = previous[signum]
        if signum == signal.SIGINT:
            raise KeyboardInterrupt
        if callable(old):
            old(signum, None)
        if old != signal.SIG_IGN:
            raise SystemExit(128 + signum)
