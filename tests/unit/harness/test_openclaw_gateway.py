"""Gateway readiness shares authentication without running a model."""

import asyncio
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx
import pytest

from alphadiana.harness.openclaw.agent import _resolve_gateway_token
from alphadiana.harness.openclaw.runtime import OpenClawRuntimeManager
from alphadiana.harness.openclaw.security import (
    is_weak_openclaw_gateway_token, resolve_openclaw_gateway_token,
)
from alphadiana.services.evaluation.job_manager import JobManager
from alphadiana.services.evaluation import sandbox_manager as deployment


@contextmanager
def gateway_server(status, payload):
    calls = []
    token = "fixture-resolved-gateway-credential"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            calls.append((self.command, self.path, self.headers.get("Authorization")))
            authenticated = self.headers.get("Authorization") == f"bearer {token}"
            body = json.dumps(payload if authenticated else {"error": "Unauthorized"}).encode()
            self.send_response(status if authenticated else 401)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", token, calls
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


@pytest.mark.parametrize(("status", "payload", "expected"), [
    (200, {"data": []}, True), (404, {}, True), (405, {}, True),
    (401, {}, False), (403, {}, False), (500, {}, False),
    (200, {"status": "Failed"}, False),
])
def test_service_and_runtime_agree_on_authenticated_readiness(
    monkeypatch, status, payload, expected,
):
    with gateway_server(status, payload) as (api_base, token, calls):
        runtime = OpenClawRuntimeManager.__new__(OpenClawRuntimeManager)
        runtime._gateway_token = token
        runtime._gateway_startup_timeout = 2
        runtime.runtime_info = lambda sandbox: {"api_base": api_base}
        sandbox = SimpleNamespace(sandbox_id="fixture")
        assert runtime._probe_gateway_alive(sandbox) is expected
        if expected:
            runtime._wait_for_gateway(sandbox)
        assert JobManager._probe_gateway(api_base, retries=0, gateway_token=token) is expected
        assert not JobManager._probe_gateway(
            api_base, retries=0, gateway_token="wrong-credential"
        )
        runtime._gateway_token = "wrong-credential"
        assert not runtime._probe_gateway_alive(sandbox)

        manager = deployment.SandboxManager()
        manager._gateway_tokens["fixture"] = token
        monkeypatch.setattr(deployment, "_get_rock_urls", lambda: ("unused", api_base))

        async def read_model(sandboxes):
            sandboxes[0].model = "fixture-model"

        monkeypatch.setattr(manager, "_read_model_from_containers", read_model)

        async def check_service_probes():
            result = await manager.probe_sandbox("fixture")
            assert result == {"gateway_ready": expected, "model": "fixture-model"}
            info = deployment.SandboxInfo("fixture", status="running", api_base=api_base)
            async with httpx.AsyncClient(trust_env=False) as client:
                await manager._probe_sandbox_gateways(client, [info])
                assert info.gateway_ready is expected
                manager._gateway_tokens["fixture"] = "wrong-credential"
                await manager._probe_sandbox_gateways(client, [info])
                assert info.gateway_ready is False
            assert not (await manager.probe_sandbox("fixture"))["gateway_ready"]

        asyncio.run(check_service_probes())
        assert calls
        assert all(method == "GET" and path.endswith("/models") for method, path, _ in calls)


@pytest.mark.parametrize("token", [None, "", "OPENCLAW", " ${OPENCLAW_GATEWAY_TOKEN} "])
def test_managed_gateway_resolves_weak_or_unexpanded_tokens(token):
    resolved = resolve_openclaw_gateway_token(token)
    assert not is_weak_openclaw_gateway_token(resolved)
    assert "${" not in resolved
    # Existing gateways retain the agent's documented legacy default.
    assert _resolve_gateway_token(token) == "OPENCLAW"


def test_explicit_gateway_authentication_is_preserved():
    token = "fixture-explicit-gateway-credential"
    assert resolve_openclaw_gateway_token(token) == token
    assert _resolve_gateway_token(token) == token
