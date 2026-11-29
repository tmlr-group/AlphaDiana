"""The packaged deterministic fixture serves real HTTP outside its source tree."""

import json
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from alphadiana.testing.native_model_fixture import model_server


def test_packaged_fixture_preserves_tool_capture_stream_auth_and_shutdown():
    opener = build_opener(ProxyHandler({}))
    tools = [
        {
            "type": "function",
            "function": {
                "name": "bash",
                "parameters": {"properties": {"command": {"type": "string"}}},
            },
        }
    ]
    request = {
        "model": "fixture-v1",
        "messages": [{"role": "user", "content": "Run the shell tool."}],
        "tools": tools,
        "return_token_ids": True,
    }
    with model_server(
        api_key="fixture-only",
        native_capture=True,
        policy_publication="step-1",
        reasoning_text="Observed the tool.",
        final_finish_reason="length",
    ) as (endpoint, requests):
        assert urlsplit(endpoint).hostname == "host.containers.internal"
        url = f"http://127.0.0.1:{urlsplit(endpoint).port}/v1/chat/completions"

        def send(payload, credential="fixture-only"):
            return opener.open(
                Request(
                    url,
                    data=json.dumps(payload).encode(),
                    headers={
                        "Authorization": "Bearer " + credential,
                        "Content-Type": "application/json",
                    },
                ),
                timeout=3,
            )

        with pytest.raises(HTTPError) as refused:
            send(request, "wrong")
        assert refused.value.code == 401 and not requests
        refused.value.close()
        with send(request) as response:
            first = json.load(response)
        choice = first["choices"][0]
        assert choice["finish_reason"] == "tool_calls"
        assert choice["token_ids"] == [200, 201]
        assert first["prompt_token_ids"] == [100, 101]
        assert first["policy_publication"] == "step-1"
        assert choice["message"]["tool_calls"][0]["function"]["name"] == "bash"
        followup = {
            **request,
            "messages": [
                *request["messages"],
                choice["message"],
                {
                    "role": "tool",
                    "tool_call_id": "fixture_call",
                    "content": "CANDIDATE_GOOD TOOL_RAN",
                },
            ],
        }
        with send(followup) as response:
            final = json.load(response)
        choice = final["choices"][0]
        assert choice["message"]["content"] == "1"
        assert choice["message"]["reasoning_content"] == "Observed the tool."
        assert choice["finish_reason"] == "length" and choice["token_ids"] == [
            200,
            201,
            202,
        ]
        with send({**followup, "stream": True}) as response:
            assert response.headers["Content-Type"] == "text/event-stream"
            stream = response.read().decode()
        assert stream.endswith("data: [DONE]\n\n")
        chunks = [
            json.loads(line[6:])
            for line in stream.splitlines()
            if line.startswith("data: {")
        ]
        assert chunks[0]["choices"][0]["delta"]["content"] == "1"
        assert chunks[-1]["choices"][0]["finish_reason"] == "length"
        assert len(requests) == 3
    with pytest.raises(OSError):
        opener.open(Request(url, data=b"{}"), timeout=1)


def test_legacy_fixture_is_the_packaged_implementation():
    from scripts.validation import native_model_fixture as legacy
    from alphadiana.testing import native_model_fixture as packaged

    assert legacy.model_server is packaged.model_server
    assert legacy.main is packaged.main


def test_packaged_fixture_module_help_does_not_start_server():
    result = subprocess.run(
        [sys.executable, "-m", "alphadiana.testing.native_model_fixture", "--help"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "--port" in result.stdout and "never a model benchmark" in result.stdout
