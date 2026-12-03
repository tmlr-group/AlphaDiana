"""Provider-boundary policy tests with explicitly constructed HTTP responses."""

from copy import deepcopy
import http.server
import json
import threading

import httpx
import pytest

from alphadiana.harness._native.token_budget import (
    NOTICE_PREFIX,
    TokenBudgetNoticeProxy,
    prepare_notice,
)
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner


def request(cap=1024, *, key="max_tokens", text="Solve the arithmetic task."):
    return {
        "model": "test-model",
        "messages": [{"role": "user", "content": text}],
        key: cap,
        "temperature": 0.7,
        "chat_template_kwargs": {"enable_thinking": True},
    }


def test_actual_post_notice_count_bounds_output_without_mutating_dialogue():
    payload = request(8192)
    original = deepcopy(payload)
    counts = iter([100, 970])
    ready = prepare_notice(payload, 1000, lambda _: next(counts))
    assert payload == original
    assert ready["max_tokens"] == 30
    assert "Input before this notice: 100 tokens" in ready["messages"][-1]["content"]
    assert (
        "Remaining context before this notice: 900 tokens"
        in ready["messages"][-1]["content"]
    )
    assert ready["temperature"] == 0.7
    assert ready["chat_template_kwargs"] == payload["chat_template_kwargs"]


@pytest.mark.parametrize("key", ["max_tokens", "max_completion_tokens"])
def test_fixed_response_cap_is_never_expanded(key):
    ready = prepare_notice(request(64, key=key), 1000, lambda _: 100)
    assert ready[key] == 64


def test_existing_pi_notice_is_replaced_once():
    payload = request()
    payload["messages"].append({"role": "user", "content": NOTICE_PREFIX + "old count"})
    ready = prepare_notice(payload, 10000, lambda _: 100)
    assert len(ready["messages"]) == 2
    assert len(payload["messages"]) == 2
    assert "old count" not in ready["messages"][-1]["content"]


@pytest.mark.parametrize("counts", [[10000], [100, 10000], [True], [0]])
def test_invalid_or_exhausted_token_counts_fail_before_generation(counts):
    values = iter(counts)
    with pytest.raises(ValueError):
        prepare_notice(request(), 10000, lambda _: next(values))


@pytest.mark.parametrize(
    "mutation", ["missing_cap", "conflicting_caps", "truncate", "invalid_cap"]
)
def test_ambiguous_output_policies_are_rejected(mutation):
    payload = request()
    if mutation == "missing_cap":
        payload.pop("max_tokens")
    elif mutation == "conflicting_caps":
        payload["max_completion_tokens"] = 100
    elif mutation == "truncate":
        payload["truncate_prompt_tokens"] = 100
    else:
        payload["max_tokens"] = True
    with pytest.raises(ValueError):
        prepare_notice(payload, 10000, lambda _: 100)


@pytest.fixture
def upstream():
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/tokenize":
                self.server.tokenize_requests.append(payload)
                if self.server.tokenize_error:
                    self.send_response(self.server.tokenize_error)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                count = len(json.dumps(payload["messages"])) + len(
                    json.dumps(payload.get("tools", []))
                )
                body = json.dumps({"count": count, "max_model_len": 1000000}).encode()
                content_type = "application/json"
            elif self.path == "/v1/chat/completions":
                self.server.generations.append(payload)
                value = {
                    "id": "test-response",
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "ok"},
                            "finish_reason": "stop",
                        }
                    ],
                }
                if payload.get("stream"):
                    body = (
                        "data: " + json.dumps(value) + "\n\ndata: [DONE]\n\n"
                    ).encode()
                    content_type = "text/event-stream"
                else:
                    body = json.dumps(value).encode()
                    content_type = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.tokenize_requests = []
    server.generations = []
    server.tokenize_error = 0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    server.base_url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def send(proxy, payload):
    return httpx.post(
        proxy.api_base + "/chat/completions",
        json=payload,
        headers={"Authorization": "Bearer " + proxy.api_key},
    )


@pytest.mark.parametrize("stream", [False, True])
def test_http_forwarding_retains_sampling_tools_and_streaming(
    upstream, tmp_path, stream
):
    proxy = TokenBudgetNoticeProxy(
        {
            "api_base": upstream.base_url,
            "api_key": "test-upstream",
            "model": "test-model",
            "context_window": 10000,
        },
        tmp_path,
    )
    proxy.start()
    try:
        payload = request(8192)
        payload["stream"] = stream
        payload["tools"] = [
            {"type": "function", "function": {"name": "add", "parameters": {}}}
        ]
        result = send(proxy, payload)
        assert result.status_code == 200
        ready = upstream.generations[-1]
        assert ready["messages"][-1]["content"].startswith(NOTICE_PREFIX)
        assert ready["max_tokens"] == 8192
        assert ready["tools"] == payload["tools"] and ready["stream"] == stream
        assert ready["temperature"] == payload["temperature"]
        assert ready["chat_template_kwargs"] == payload["chat_template_kwargs"]
        assert len(upstream.tokenize_requests) == 2
        assert upstream.tokenize_requests[-1]["tools"] == payload["tools"]
        assert proxy.records[-1]["effective_output_tokens"] == ready["max_tokens"]
    finally:
        proxy.stop()
    receipt = (tmp_path / "solver-token-budget.jsonl").read_text()
    assert "test-upstream" not in receipt and proxy.api_key not in receipt


def test_tokenizer_failure_does_not_forward_generation(upstream, tmp_path):
    upstream.tokenize_error = 401
    proxy = TokenBudgetNoticeProxy(
        {"api_base": upstream.base_url, "model": "test-model", "context_window": 10000},
        tmp_path,
    )
    proxy.start()
    try:
        result = send(proxy, request())
        assert result.status_code == 422
        assert not upstream.generations
        assert len(upstream.tokenize_requests) == 1
        assert proxy.records[-1]["generation_forwarded"] is False
        assert proxy.records[-1]["upstream_status"] == 401
    finally:
        proxy.stop()


def test_followup_and_compacted_history_refresh_the_notice(upstream, tmp_path):
    proxy = TokenBudgetNoticeProxy(
        {"api_base": upstream.base_url, "model": "test-model", "context_window": 10000},
        tmp_path,
    )
    proxy.start()
    try:
        first = request(20000, text="Old history " * 300)
        assert send(proxy, first).status_code == 200
        second = request(20000, text="Short compacted summary.")
        second["messages"] += [
            {"role": "assistant", "content": "tool requested"},
            {"role": "tool", "tool_call_id": "call-1", "content": "result"},
        ]
        assert send(proxy, second).status_code == 200
        assert proxy.records[1]["prompt_tokens"] < proxy.records[0]["prompt_tokens"]
        assert (
            proxy.records[1]["effective_output_tokens"]
            > proxy.records[0]["effective_output_tokens"]
        )
        for payload in upstream.generations:
            assert (
                sum(
                    m.get("content", "").startswith(NOTICE_PREFIX)
                    for m in payload["messages"]
                )
                == 1
            )
    finally:
        proxy.stop()


@pytest.mark.parametrize("agent_name", ["pi", "terminus2", "mini_swe_agent"])
def test_canonical_runner_binding_applies_to_each_selected_agent(
    upstream, tmp_path, agent_name
):
    declared = {
        "model": "test-model",
        "api_base": upstream.base_url,
        "api_key": "test-key",
        "context_window": 10000,
        "max_tokens": 1024,
        "token_budget_notice": True,
    }
    original = deepcopy(declared)
    runner = Runner(
        ExperimentConfig(
            agent_name=agent_name,
            agent_version="1",
            benchmark_name="test",
            scorer_name="test",
            agent_config=declared,
            output_dir=str(tmp_path),
        )
    )
    try:
        material = runner._agent_setup_config()
        assert "token_budget_notice" not in material
        assert material["api_base"] != declared["api_base"]
        response = httpx.post(
            material["api_base"] + "/chat/completions",
            json=request(),
            headers={"Authorization": "Bearer " + material["api_key"]},
        )
        assert response.status_code == 200
        assert upstream.generations[-1]["messages"][-1]["content"].startswith(
            NOTICE_PREFIX
        )
        assert runner.config.agent_config == original
        assert runner._agent_setup_config() == material
    finally:
        runner.teardown()
    assert (tmp_path / "solver-token-budget.jsonl").is_file()


def test_disabled_policy_keeps_original_routing_and_is_not_sent_to_agent(tmp_path):
    config = {
        "model": "test-model",
        "api_base": "http://127.0.0.1:1/v1",
        "token_budget_notice": False,
    }
    runner = Runner(
        ExperimentConfig(
            agent_name="pi",
            agent_version="1",
            benchmark_name="test",
            scorer_name="test",
            agent_config=config,
            output_dir=str(tmp_path),
        )
    )
    try:
        assert runner._agent_setup_config() == {
            key: value for key, value in config.items() if key != "token_budget_notice"
        }
        assert runner._token_budget_proxy is None
    finally:
        runner.teardown()


def test_unsupported_generation_route_is_not_silently_unbudgeted(upstream, tmp_path):
    proxy = TokenBudgetNoticeProxy(
        {"api_base": upstream.base_url, "model": "test-model", "context_window": 10000},
        tmp_path,
    )
    proxy.start()
    try:
        response = httpx.post(
            proxy.api_base + "/responses",
            json={"model": "test-model"},
            headers={"Authorization": "Bearer " + proxy.api_key},
        )
        assert response.status_code == 422
        assert not upstream.generations and not upstream.tokenize_requests
    finally:
        proxy.stop()


def test_explicit_false_removes_legacy_pi_notice_without_changing_cap(
    upstream, tmp_path
):
    config = {
        "model": "test-model",
        "api_base": upstream.base_url,
        "context_window": 10000,
        "runtime_settings": {"output_budget": "remaining_context"},
        "token_budget_notice": False,
    }
    runner = Runner(
        ExperimentConfig(
            agent_name="pi",
            agent_version="1",
            benchmark_name="test",
            scorer_name="test",
            agent_config=config,
            output_dir=str(tmp_path),
        )
    )
    try:
        material = runner._agent_setup_config()
        payload = request(1234)
        payload["messages"].append(
            {"role": "user", "content": NOTICE_PREFIX + "legacy"}
        )
        response = httpx.post(
            material["api_base"] + "/chat/completions",
            json=payload,
            headers={"Authorization": "Bearer " + material["api_key"]},
        )
        assert response.status_code == 200
        assert len(upstream.generations[-1]["messages"]) == 1
        assert upstream.generations[-1]["max_tokens"] == 1234
        assert not upstream.tokenize_requests
    finally:
        runner.teardown()


def test_runner_identity_is_stable_across_private_proxy_ports(upstream, tmp_path):
    from types import SimpleNamespace

    config = {
        "model": "test-model",
        "api_base": upstream.base_url,
        "context_window": 10000,
        "token_budget_notice": True,
    }
    runners = [
        Runner(
            ExperimentConfig(
                agent_name="pi",
                agent_version="1",
                benchmark_name="test",
                scorer_name="test",
                agent_config=deepcopy(config),
                output_dir=str(tmp_path / str(i)),
            )
        )
        for i in range(2)
    ]
    try:
        material = [runner._agent_setup_config() for runner in runners]
        assert material[0]["api_base"] != material[1]["api_base"]
        identities = [
            runner._agent_execution_identity(
                SimpleNamespace(
                    execution_identity=lambda m=m: {
                        "schema": "test-native",
                        "settings": {"api_base": m["api_base"], "model": m["model"]},
                    }
                )
            )
            for runner, m in zip(runners, material)
        ]
        assert identities[0] == identities[1]
        assert identities[0]["agent"]["settings"]["api_base"] == upstream.base_url
        assert identities[0]["request_policy"]["enabled"] is True
        runners[1].config.agent_config["context_window"] = 9999
        assert (
            runners[1]._agent_execution_identity(
                SimpleNamespace(execution_identity=lambda: identities[1]["agent"])
            )
            != identities[0]
        )
    finally:
        for runner in runners:
            runner.teardown()


def test_policy_is_retained_for_agents_without_native_identity(tmp_path):
    config = {"token_budget_notice": False}
    runner = Runner(
        ExperimentConfig(
            agent_name="test",
            agent_version="1",
            benchmark_name="test",
            scorer_name="test",
            agent_config=config,
            output_dir=str(tmp_path),
        )
    )
    identity = runner._agent_execution_identity(object())
    assert identity["agent"] is None
    assert identity["request_policy"]["enabled"] is False
    config.pop("token_budget_notice")
    assert runner._agent_execution_identity(object()) is None
