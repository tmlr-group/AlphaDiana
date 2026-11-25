"""Permission failures during shutdown must not hide a residual process group."""

import signal
import subprocess

import pytest

from alphadiana.services.evaluation.analysis_jobs import _signal_owned_group


@pytest.mark.parametrize("group_state", ["gone", "denied", "live"])
def test_exited_child_permission_race_requires_missing_group(monkeypatch, group_state):
    calls = []

    class ExitedChild:
        pid = 1234567

        def wait(self, timeout):
            assert timeout == 0.1
            return 0

    def killpg(pid, signum):
        calls.append((pid, signum))
        if signum == signal.SIGTERM or group_state == "denied":
            raise PermissionError("fixture denied")
        if group_state == "gone":
            raise ProcessLookupError("fixture exited")

    monkeypatch.setattr("os.killpg", killpg)
    if group_state == "gone":
        _signal_owned_group(ExitedChild(), signal.SIGTERM)
    else:
        with pytest.raises(PermissionError, match="fixture denied"):
            _signal_owned_group(ExitedChild(), signal.SIGTERM)
    assert calls == [(ExitedChild.pid, signal.SIGTERM), (ExitedChild.pid, 0)]


def test_live_child_permission_error_remains_visible(monkeypatch):
    class LiveChild:
        pid = 1234567

        def wait(self, timeout):
            raise subprocess.TimeoutExpired("fixture", timeout)

    def denied(pid, signum):
        raise PermissionError("fixture denied")

    monkeypatch.setattr("os.killpg", denied)
    with pytest.raises(PermissionError, match="fixture denied"):
        _signal_owned_group(LiveChild(), signal.SIGTERM)
