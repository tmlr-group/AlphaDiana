"""Constructed protocol fixtures qualify the recipe, never an actual model."""

import importlib.util
import json
from pathlib import Path
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest


@pytest.fixture
def recipe():
    path = (
        Path(__file__).resolve().parents[2]
        / "scripts/validation/validate_server_endpoint.py"
    )
    spec = importlib.util.spec_from_file_location("server_endpoint_recipe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def endpoint(tmp_path):
    calls = []
    answer = ["5"]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(payload)
            body = json.dumps(
                {
                    "model": payload["model"],
                    "choices": [
                        {"message": {"content": answer[0]}, "finish_reason": "stop"}
                    ],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 1,
                        "total_tokens": 13,
                    },
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    record = tmp_path / "runtime.json"
    record.write_text('{"kind":"constructed_protocol_fixture"}')
    options = {
        "api_base": f"http://127.0.0.1:{server.server_port}/v1",
        "model": "constructed",
        "evidence_kind": "protocol-fixture",
        "runtime_record": str(record),
    }
    try:
        yield options, calls, answer
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
        assert not thread.is_alive()


@pytest.fixture
def provider_fixture(recipe, monkeypatch):
    # Source protocol tests do not replace cold installed-process validation.
    monkeypatch.setattr(
        recipe, "installed_identity", lambda: {"test_only": "source_protocol_fixture"}
    )
    from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry

    monkeypatch.setattr(AgentRegistry, "_registry", dict(AgentRegistry._registry))
    monkeypatch.setattr(
        BenchmarkRegistry, "_registry", dict(BenchmarkRegistry._registry)
    )
    AgentRegistry._registry.pop(recipe.NAME, None)
    BenchmarkRegistry._registry.pop(recipe.NAME, None)


@pytest.mark.parametrize("mode", ["direct", "service"])
def test_real_http_fixture_one_call_correct_score_and_no_resume_call(
    recipe, provider_fixture, endpoint, tmp_path, mode
):
    options, calls, _ = endpoint
    output = tmp_path / mode
    recipe.child(mode, recipe.profile(options), output)
    receipt = json.loads((output / "receipt.json").read_text())
    assert receipt["status"] == "passed"
    assert receipt["evidence_kind"] == "protocol-fixture"
    assert receipt["result"]["correct"] is True
    assert receipt["model_requests"] == 1 and receipt["resume_model_requests"] == 0
    if mode == "service":
        assert receipt["service_task_retries"] == 0
    assert len(calls) == 1
    assert calls[0]["seed"] == 0 and calls[0]["temperature"] == 0
    assert calls[0]["max_tokens"] == 512
    assert calls[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert calls[0]["messages"] == [{"role": "user", "content": recipe.PROMPT}]
    assert "evaluator-only" not in json.dumps(calls)


def test_wrong_actual_answer_fails_despite_valid_scored_record(
    recipe, provider_fixture, endpoint, tmp_path
):
    options, calls, answer = endpoint
    answer[0] = "6"
    with pytest.raises(AssertionError, match="independent scorer"):
        recipe.child("direct", recipe.profile(options), tmp_path / "wrong")
    report = json.loads((tmp_path / "wrong/receipt.json").read_text())
    assert report["status"] == "failed" and len(calls) == 1


def test_actual_model_accepts_explicit_existing_service_port(recipe, tmp_path):
    record = tmp_path / "runtime.json"
    options = {
        "api_base": "http://127.0.0.1:18957/v1",
        "model": "admitted-model",
        "evidence_kind": "actual-model",
        "runtime_record": str(record),
    }
    record.write_text(
        json.dumps({"api_base": options["api_base"], "model": options["model"]})
    )
    assert recipe.profile(options) == options


def test_installed_provider_check_does_not_scan_package_contents(
    recipe, tmp_path, monkeypatch
):
    monkeypatch.setattr(recipe.sys, "prefix", str(tmp_path))
    origins = {
        name: tmp_path / "site-packages" / name / "__init__.py"
        for name in ("alphacore", "alphadiana")
    }
    monkeypatch.setattr(
        recipe.importlib.util,
        "find_spec",
        lambda name: (
            SimpleNamespace(origin=str(origins[name])) if name in origins else None
        ),
    )
    monkeypatch.setattr(
        recipe.importlib.metadata,
        "distribution",
        lambda name: SimpleNamespace(version="test", read_text=lambda _: None),
    )

    def no_scan(*args, **kwargs):
        pytest.fail("Acceptance must not recursively fingerprint installed providers")

    monkeypatch.setattr(Path, "rglob", no_scan)
    assert recipe.installed_identity() == {
        name: {"version": "test", "origin": str(path.parent)}
        for name, path in origins.items()
    }


@pytest.mark.parametrize("port", [19641, 19642])
def test_actual_profile_binds_explicit_endpoint_and_model_to_runtime_record(
    recipe, tmp_path, port
):
    record = tmp_path / "runtime.json"
    options = {
        "api_base": f"http://127.0.0.1:{port}/v1",
        "model": "admitted-model",
        "evidence_kind": "actual-model",
        "runtime_record": str(record),
    }
    record.write_text(
        json.dumps({"api_base": options["api_base"], "model": options["model"]})
    )
    assert recipe.profile(options) == options


@pytest.mark.parametrize(
    "runtime",
    [
        {"api_base": "http://127.0.0.1:19641/v1", "model": "admitted-model"},
        {"api_base": "http://127.0.0.1:19642/v1", "model": "another-model"},
        {},
        [],
    ],
)
def test_actual_admission_mismatch_fails_before_request(
    recipe, tmp_path, monkeypatch, runtime
):
    record = tmp_path / "runtime.json"
    record.write_text(json.dumps(runtime))
    options = {
        "api_base": "http://127.0.0.1:19642/v1",
        "model": "admitted-model",
        "evidence_kind": "actual-model",
        "runtime_record": str(record),
    }
    monkeypatch.setattr(
        recipe, "build_opener", lambda *args: pytest.fail("No HTTP request allowed")
    )
    with pytest.raises(ValueError, match="match the runtime admission record"):
        recipe.profile(options)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/v1",
        "http://127.0.0.1:19641/v1?token=x",
        "http://user:secret@127.0.0.1:19641/v1",
        "http://127.0.0.1:0/v1",
    ],
)
def test_profiles_refuse_nonlocal_or_credential_urls(recipe, endpoint, url):
    options, _, _ = endpoint
    options["api_base"] = url
    with pytest.raises(ValueError, match="loopback"):
        recipe.profile(options)
