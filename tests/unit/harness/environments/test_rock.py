from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from alphadiana.harness.environments import rock


def test_rock_session_reads_sdk_response_content(monkeypatch):
    @dataclass
    class ReadRequest:
        path: str

    class Client:
        async def read_file(self, request):
            assert request.path == "/tmp/result.txt"
            return SimpleNamespace(content="first line\nsecond line\n")

    monkeypatch.setattr(rock, "ReadFileRequest", ReadRequest, raising=False)
    monkeypatch.setattr(rock, "ROCKClientSandbox", Client)
    session = object.__new__(rock.ROCKSession)
    session._sandbox = Client()

    assert session.read_text("/tmp/result.txt") == "first line\nsecond line\n"


def test_rock_stops_owned_sandbox_when_bash_session_setup_fails(monkeypatch):
    stops = []

    class Client:
        sandbox_id = "owned"

        async def stop(self):
            stops.append(self.url)

    async def fail_session(_sandbox):
        raise RuntimeError("shell startup failed")

    monkeypatch.setattr(rock, "_require_rock_sdk", lambda: None)
    monkeypatch.setattr(rock, "_resolve_runtime_session", fail_session)
    monkeypatch.setattr(rock.ROCKSession, "_start_sandbox", lambda _self: Client())

    with pytest.raises(RuntimeError, match="shell startup failed"):
        rock.ROCKSession(
            admin_base_url="http://127.0.0.1:18390",
            proxy_base_url="http://127.0.0.1:18391",
            image="fixture",
            memory="512m",
            cpus=1,
            startup_timeout=1,
            auto_clear_seconds=10,
        )

    assert stops == ["http://127.0.0.1:18390/apis/envs/sandbox/v1"]


@pytest.mark.parametrize("confirmed", [False, True])
def test_rock_close_retries_owned_stop_after_workspace_cleanup_failure(
    monkeypatch, confirmed
):
    stops = []

    class Client:
        sandbox_id = "owned"

        async def stop(self):
            stops.append(self.url)
            if len(stops) == 1:
                raise RuntimeError("transient stop failure")

    session = object.__new__(rock.ROCKSession)
    session._sandbox = Client()
    session._admin_base_url = "http://127.0.0.1:18390"

    def cleanup():
        raise RuntimeError("workspace unavailable")

    monkeypatch.setattr(session, "_cleanup_workspace", cleanup)
    monkeypatch.setattr(rock.time, "sleep", lambda _seconds: None)
    (session.close_confirmed if confirmed else session.close)()
    assert stops == ["http://127.0.0.1:18390/apis/envs/sandbox/v1"] * 2


def test_legacy_rock_close_preserves_best_effort_shutdown(monkeypatch):
    session = object.__new__(rock.ROCKSession)
    session._sandbox = SimpleNamespace(sandbox_id="owned")
    monkeypatch.setattr(session, "_cleanup_workspace", lambda: None)
    session.close()
