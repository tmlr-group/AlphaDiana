"""Actual local HTTP and native Pi paths; constructed model outputs, never live accuracy."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("alphadiana.harness.base")

from alphadiana.analysis.export import ReportGenerator
from alphadiana.results.store import ResultStore

from alphadiana.measurement.contracts import JudgmentRequest
from alphadiana.measurement.runtime import MeasurementConfig, MeasurementJudge

IMAGE = os.environ.get("ALPHAHEBE_MEASUREMENT_IMAGE")
FAKE_IMAGE = "sha256:" + "a" * 64
GOOD = json.dumps({"verdict": "correct", "rationale": "Computed four", "evidence": ["2 + 2 = 4"]})
_MISSING = object()


def test_direct_dispatch_uses_admitted_worker_without_source_rescans(tmp_path, monkeypatch):
    import alphadiana.measurement.runtime as runtime

    with model_server() as (endpoint, calls):
        judge = MeasurementJudge(MeasurementConfig(model="fixture", api_base=endpoint, image=FAKE_IMAGE), arm="direct")
        root = Path(runtime.__file__).parent
        read_bytes, read_text = Path.read_bytes, Path.read_text

        def guarded_bytes(path, *args, **kwargs):
            if path.parent == root and path.suffix in {".py", ".ts"}:
                pytest.fail("dispatch must use owned code resources")
            return read_bytes(path, *args, **kwargs)

        def guarded_text(path, *args, **kwargs):
            if path.parent == root and path.suffix in {".py", ".ts"}:
                pytest.fail("dispatch must use owned code resources")
            return read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_bytes", guarded_bytes)
        monkeypatch.setattr(Path, "read_text", guarded_text)
        result = judge.judge(
            request(), execution_id=uuid.uuid4().hex, output_dir=tmp_path / "owned-worker"
        )
        assert result.valid, result.error
        assert result.verdict == "correct"
        assert len(calls) == 1


@contextmanager
def model_server(
    *,
    answer=GOOD,
    status=200,
    delay=0,
    tool_code=None,
    reported_usage=True,
    usage_override=None,
    reported_model=None,
    omit_model=False,
    top_level_error=_MISSING,
    choices_override=_MISSING,
):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            time.sleep(delay)
            if status != 200:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "error": {
                                "message": "fixture provider failure",
                                "type": "server_error",
                                "code": "fixture_error",
                            }
                        }
                    ).encode()
                )
                return
            has_tool = any(message.get("role") == "tool" for message in body["messages"])
            call = tool_code is not None and not has_tool
            message = {"role": "assistant", "content": None if call else answer}
            if call:
                message["tool_calls"] = [
                    {
                        "id": "call-python-1",
                        "type": "function",
                        "function": {
                            "name": "python",
                            "arguments": json.dumps({"code": tool_code}),
                        },
                    }
                ]
            finish = "tool_calls" if call else "stop"
            usage = (
                usage_override
                if usage_override is not None
                else {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
            )
            result = {
                "id": "fixture-completion",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"] if reported_model is None else reported_model,
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": usage if reported_usage else None,
            }
            if choices_override is not _MISSING:
                result["choices"] = choices_override
            if omit_model:
                result.pop("model")
            if top_level_error is not _MISSING:
                result["error"] = top_level_error
            self.send_response(200)
            if body.get("stream"):
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                base = {key: result[key] for key in ("id", "created", "model")}
                base["object"] = "chat.completion.chunk"
                delta = {"role": "assistant"}
                if call:
                    delta["tool_calls"] = [{"index": 0, **message["tool_calls"][0]}]
                else:
                    delta.update(content=answer, reasoning_content="Independent verification.")
                chunks = [
                    {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                    {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
                ]
                if reported_usage:
                    chunks.append({**base, "choices": [], "usage": usage})
                wire = (
                    "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks)
                    + "data: [DONE]\n\n"
                )
                self.wfile.write(wire.encode())
            else:
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(result).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request():
    return JudgmentRequest(
        "b" * 40,
        "item",
        0,
        "Compute 2 + 2",
        "exactMatch",
        "4",
        solver_id="solver-private",
        solver_trajectory_ref="solver://sha256/" + "c" * 64,
        solver_trajectory=({"role": "assistant", "content": "I obtain four"},),
    )


def config(endpoint, **overrides):
    return MeasurementConfig("fixture", endpoint, IMAGE or FAKE_IMAGE, **overrides)


def run(judge, tmp_path):
    return judge.judge(
        request(), execution_id=uuid.uuid4().hex, output_dir=tmp_path / "measurement"
    )


def test_direct_roundtrip_uses_same_instructions_and_persists_trace(tmp_path):
    with model_server() as (endpoint, calls):
        settings = config(endpoint)
        result = run(MeasurementJudge(settings, arm="direct"), tmp_path)
    assert result.valid, result.error
    assert result.verdict == "correct"
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    assert result.usage.model_calls == 1
    assert calls[0]["messages"][0]["content"] == settings.instructions
    visible = json.loads(calls[0]["messages"][1]["content"])
    assert set(visible) == {
        "problem",
        "solver_final_answer",
        "solver_trajectory",
        "answer_type",
        "attachment_refs",
    }
    assert visible["problem"] == request().problem
    assert visible["solver_final_answer"] == request().solver_final_answer
    assert "scope" not in visible and "solver_record_digest" not in visible
    trace = json.loads(Path(result.trace_ref).read_text())
    assert trace["schema_version"] == "alphadiana_trace.v1"
    assert trace["request"]["system_prompt"] == settings.instructions
    assert trace["final_output"]["answer"] == GOOD
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["score_status"] == "valid_scored" and row["score"] == 1
    assert row["ground_truth"] == ""
    assert json.loads(row["problem"]) == request().to_dict()
    store = ResultStore(str(tmp_path / "measurement"), "judgment")
    assert store.load() == [row]
    summary = ReportGenerator().generate(store)
    assert summary.valid_scored == 1 and summary.failed == 0


@pytest.mark.parametrize(
    "answer,reason",
    [
        ("broken", "parse_failure"),
        ('{"verdict":"cannot determine","rationale":"?","evidence":[]}', "cannot_determine"),
    ],
)
def test_invalid_protocol_is_persisted_without_a_score(tmp_path, answer, reason):
    with model_server(answer=answer) as (endpoint, _):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == reason
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["score"] is None and row["correct"] is None
    assert row["score_status"] == "scorer_error"
    assert Path(result.trace_ref).exists()


def test_provider_error_is_not_incorrect(tmp_path):
    with model_server(status=503) as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert "fixture provider failure" in result.error
    assert len(calls) == 1


def test_direct_top_level_provider_error_is_invalid_and_keeps_private_response(tmp_path):
    error = {"message": "provider callback failure", "type": "server_error"}
    with model_server(top_level_error=error) as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert "provider callback failure" in result.error
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    assert row["token_usage"]["prompt_tokens"] == 10
    assert row["token_usage"]["completion_tokens"] == 4
    assert row["response_json"]["error"] == error
    assert len(calls) == 1


@pytest.mark.parametrize(
    "choices",
    [
        [],
        None,
        [{"index": 0, "message": None, "finish_reason": "stop"}],
        [
            {
                "index": 0,
                "message": {"role": "assistant", "content": GOOD},
                "finish_reason": "content_filter",
            }
        ],
    ],
    ids=["empty-choices", "null-choices", "null-message", "filtered-completion"],
)
def test_direct_invalid_completion_preserves_response_and_usage(tmp_path, choices):
    with model_server(choices_override=choices) as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    assert result.usage.model_calls == 1
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    assert row["response_json"]["id"] == "fixture-completion"
    assert row["request_messages"] == calls[0]["messages"]
    assert json.loads(Path(result.trace_ref).read_text())["schema_version"] == "alphadiana_trace.v1"
    assert len(calls) == 1


def test_direct_unexpected_tool_call_preserves_private_evidence(tmp_path):
    with model_server(tool_code="result = 4") as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert result.usage.model_calls == 1 and result.usage.tool_calls == 0
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    choice = row["response_json"]["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    assert choice["message"]["tool_calls"][0]["function"]["name"] == "python"
    assert row["request_messages"] == calls[0]["messages"]
    assert Path(result.trace_ref).is_file()
    assert len(calls) == 1


def test_direct_null_provider_error_field_is_ignored(tmp_path):
    with model_server(top_level_error=None) as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert result.valid, result.error
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    assert len(calls) == 1


def test_direct_reported_model_must_match_frozen_identity(tmp_path):
    with model_server(reported_model="actual-other-model") as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert "actual-other-model" in result.error
    assert result.usage.prompt_tokens == 10 and result.usage.completion_tokens == 4
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    assert row["token_usage"]["prompt_tokens"] == 10
    assert row["token_usage"]["completion_tokens"] == 4
    assert row["response_json"]["model"] == "actual-other-model"
    assert len(calls) == 1


def test_direct_missing_reported_model_is_invalid(tmp_path):
    with model_server(omit_model=True) as (endpoint, calls):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error"
    assert "None" in result.error
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    assert row["response_json"]["model"] is None
    assert len(calls) == 1


def test_direct_has_bounded_total_deadline(tmp_path):
    with model_server(delay=4) as (endpoint, calls):
        start = time.monotonic()
        result = run(
            MeasurementJudge(config(endpoint, timeout_seconds=1.5), arm="direct"), tmp_path
        )
        assert time.monotonic() - start < 3
        assert len(calls) == 1
    assert not result.valid and result.invalid_reason == "timeout"


def test_unavailable_usage_is_null_not_zero(tmp_path):
    with model_server(reported_usage=False) as (endpoint, _):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert result.valid
    assert result.usage.prompt_tokens is None and result.usage.completion_tokens is None


@pytest.mark.skipif(not IMAGE, reason="Set ALPHAHEBE_MEASUREMENT_IMAGE for real Pi/container tests")
def test_real_pi_python_and_persisted_tools_under_restrictive_umask(tmp_path):
    old = os.umask(0o077)
    try:
        with model_server(
            tool_code="result = {'calculation': 2 + 2, 'task': task, 'answer': answer}"
        ) as (endpoint, calls):
            settings = config(
                endpoint,
                transport_network=os.environ.get(
                    "ALPHAHEBE_MEASUREMENT_TRANSPORT_NETWORK",
                    "slirp4netns:allow_host_loopback=true",
                ),
            )
            if settings.transport_network != "host":
                from dataclasses import replace

                settings = replace(
                    settings, api_base=endpoint.replace("127.0.0.1", "host.containers.internal")
                )
            result = run(MeasurementJudge(settings, arm="pi"), tmp_path)
        assert result.valid, result.error
        assert len(calls) == 2
        assert {tool["function"]["name"] for tool in calls[0]["tools"]} == {"python"}
        tool = next(m for m in calls[-1]["messages"] if m["role"] == "tool")
        assert "Compute 2 + 2" in str(tool) and "calculation" in str(tool)
        assert result.usage.prompt_tokens == 20 and result.usage.completion_tokens == 8
        trace = json.loads(Path(result.trace_ref).read_text())
        tool_calls = [call for step in trace["steps"] for call in step.get("tool_calls", [])]
        tool_results = [value for step in trace["steps"] for value in step.get("tool_results", [])]
        assert tool_calls[0]["id"] == tool_results[0]["tool_use_id"]
        row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
        assert row["response_json"]["native_events"]
    finally:
        os.umask(old)


def test_direct_reported_zero_usage_stays_zero(tmp_path):
    with model_server(
        usage_override={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    ) as (endpoint, _):
        result = run(MeasurementJudge(config(endpoint), arm="direct"), tmp_path)
    assert result.valid
    assert result.usage.prompt_tokens == 0 and result.usage.completion_tokens == 0


def test_pi_completed_usage_counts_duplicates_once_and_requires_known_totals():
    from alphadiana.harness.base import AgentResponse

    from alphadiana.measurement.runtime import _model_calls, _pi_usage

    first = {
        "role": "assistant",
        "timestamp": 1,
        "usage": {"input": 10, "output": 4, "cacheRead": 2, "cacheWrite": 0},
    }
    second = {**first, "timestamp": 2}
    response = AgentResponse(
        answer="4",
        response_json={
            "native_events": [{"type": "message_end", "message": m} for m in [first, first, second]]
        },
    )
    assert _pi_usage(response) == {"prompt_tokens": 24, "completion_tokens": 8}
    assert _model_calls(response, "pi") == 2
    second["usage"] = {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
    assert _pi_usage(response) == {}


@pytest.mark.parametrize("reported_model", ["other-model", None])
def test_pi_reported_model_identity_is_required(tmp_path, monkeypatch, reported_model):
    from alphadiana.harness.base import AgentResponse

    message = {"role": "assistant"}
    if reported_model is not None:
        message["model"] = reported_model
    response = AgentResponse(
        answer=GOOD,
        finish_reason="stop",
        response_json={"native_events": [{"type": "message_end", "message": message}]},
    )
    judge = MeasurementJudge(config("http://127.0.0.1:1"), arm="pi")
    monkeypatch.setattr(judge, "_pi", lambda *_args: (response, []))
    result = run(judge, tmp_path)
    assert not result.valid and result.invalid_reason == "provider_error", result.error
    row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
    assert row["correct"] is None and row["score"] is None
    assert row["response_json"]["native_events"][0]["message"].get("model") == reported_model


def test_pi_matching_reported_model_is_accepted(tmp_path, monkeypatch):
    from alphadiana.harness.base import AgentResponse

    response = AgentResponse(
        answer=GOOD,
        finish_reason="stop",
        response_json={
            "native_events": [
                {
                    "type": "message_end",
                    "message": {"role": "assistant", "model": "fixture"},
                }
            ]
        },
    )
    judge = MeasurementJudge(config("http://127.0.0.1:1"), arm="pi")
    monkeypatch.setattr(judge, "_pi", lambda *_args: (response, []))
    result = run(judge, tmp_path)
    assert result.valid, result.error


@pytest.mark.skipif(not IMAGE, reason="Set ALPHAHEBE_MEASUREMENT_IMAGE for real Pi/container tests")
@pytest.mark.parametrize("status,reported_usage", [(503, True), (200, False)])
def test_real_pi_provider_error_trace_and_unavailable_usage(tmp_path, status, reported_usage):
    with model_server(status=status, reported_usage=reported_usage) as (endpoint, calls):
        result = run(
            MeasurementJudge(
                config(
                    endpoint,
                    transport_network=os.environ.get(
                        "ALPHAHEBE_MEASUREMENT_TRANSPORT_NETWORK",
                        "slirp4netns:allow_host_loopback=true",
                    ),
                ),
                arm="pi",
            ),
            tmp_path,
        )
    assert calls
    if status == 503:
        assert not result.valid and result.invalid_reason == "provider_error", result.error
        row = json.loads((tmp_path / "measurement/judgment.jsonl").read_text())
        assert row["correct"] is None and row["score"] is None
        assert row["response_json"]["native_events"]
        assert any(
            event["message"].get("stopReason") == "error"
            for event in row["response_json"]["native_events"]
        )
    else:
        assert result.valid, result.error
        assert result.usage.prompt_tokens is None and result.usage.completion_tokens is None
    assert Path(result.trace_ref).is_file()


@pytest.mark.skipif(not IMAGE, reason="Set ALPHAHEBE_MEASUREMENT_IMAGE for real Pi/container tests")
def test_real_pi_outer_deadline_cancels_active_python_and_keeps_partial_trace(tmp_path):
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

    cli = PodmanCLI()
    before = set(cli.list_ids(labels={"alphahebe.measurement": "python-tool"}))
    with model_server(tool_code="import time; time.sleep(60)") as (endpoint, calls):
        result = run(
            MeasurementJudge(
                config(
                    endpoint,
                    timeout_seconds=8,
                    tool_timeout_seconds=60,
                    transport_network=os.environ.get(
                        "ALPHAHEBE_MEASUREMENT_TRANSPORT_NETWORK",
                        "slirp4netns:allow_host_loopback=true",
                    ),
                ),
                arm="pi",
            ),
            tmp_path,
        )
    assert calls
    assert not result.valid and result.invalid_reason == "timeout", result.error
    assert result.usage.wall_seconds < 20
    assert set(cli.list_ids(labels={"alphahebe.measurement": "python-tool"})) <= before
    trace = json.loads(Path(result.trace_ref).read_text())
    assert any(step.get("tool_calls") for step in trace["steps"])
