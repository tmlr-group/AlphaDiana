"""Capture accounting and context joins never infer causality from order."""

import copy
import hashlib
import json

import pytest

from alphadiana.analysis.measurements import captured_provider_usage
from alphadiana.analysis.pipeline import Analyzer
from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.inspection.provider_capture import context_events, read_capture


def fixture(tmp_path, *, complete=True):
    record = {
        "task_id": "aime", "problem": "Return 62", "predicted": "62",
        "sample_index": 0, "score": 1, "correct": True, "agent_name": "opencode",
        "token_usage": {"prompt_tokens": 1, "completion_tokens": 1},
        "metadata": {"execution_id": "execution"},
    }
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    capture = {
        "schema_version": 1, "scope": "single_workflow_provider_capture",
        "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "execution_id": "execution", "task_id": "aime", "sample_index": 0,
        "complete": complete, "requests": [
            {"call_id": "parent", "request": {"model": "qwen", "messages": []},
             "response": {"content": "62"}, "usage": {"prompt_tokens": 10, "completion_tokens": 2}},
            {"call_id": "child", "request": {"model": "qwen", "messages": []},
             "response": {"content": "62"}, "usage": {"prompt_tokens": 20, "completion_tokens": 3}},
        ],
    }
    path.with_suffix(".provider-capture.json").write_text(json.dumps(capture))
    return source, record, read_capture(source, record)


@pytest.mark.parametrize("key,value", [
    ("result_sha256", "wrong"), ("execution_id", "wrong"), ("task_id", "wrong"),
    ("sample_index", 1), ("schema_version", True),
])
def test_capture_rejects_wrong_binding(tmp_path, key, value):
    source, record, capture = fixture(tmp_path)
    capture[key] = value
    source.path.with_suffix(".provider-capture.json").write_text(json.dumps(capture))
    with pytest.raises(ValueError, match="bound"):
        read_capture(source, record)


def test_capture_rejects_duplicate_calls_and_malformed_context(tmp_path):
    source, record, capture = fixture(tmp_path)
    capture["requests"][1]["call_id"] = "parent"
    path = source.path.with_suffix(".provider-capture.json")
    path.write_text(json.dumps(capture))
    with pytest.raises(ValueError, match="identity"):
        read_capture(source, record)
    capture["requests"][1]["call_id"] = "child"
    capture["requests"][0]["request"]["messages"] = ["bad"]
    path.write_text(json.dumps(capture))
    with pytest.raises(ValueError, match="context"):
        read_capture(source, record)


def test_children_charged_once_override_parent_only_total(tmp_path):
    source, record, _ = fixture(tmp_path)
    usage = captured_provider_usage(source, record)
    assert usage.output_tokens == 5
    assert usage.provenance["input_tokens"] == 30
    row = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert row["total_input_tokens"] == 30
    assert row["total_output_tokens"] == 5


def test_partial_capture_stays_unknown(tmp_path):
    source, record, capture = fixture(tmp_path, complete=False)
    capture["requests"][1]["usage"] = None
    source.path.with_suffix(".provider-capture.json").write_text(json.dumps(capture))
    assert captured_provider_usage(source, record).output_tokens is None
    row = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert row["total_input_tokens"] is None
    assert row["total_output_tokens"] is None
    assert row["observed_input_tokens"] == 10
    assert row["observed_output_tokens"] == 2


def test_snapshot_freezes_bound_capture_between_plugins(tmp_path):
    source, _, _ = fixture(tmp_path)
    seen = []

    class Probe:
        def __init__(self, name):
            self.name = name

        def measure(self, sources):
            retained = sources[0]
            seen.append(captured_provider_usage(retained, retained.records()[0]).output_tokens)
            source.path.with_suffix(".provider-capture.json").write_text("{}")
            return WorkflowMetrics().measure(sources)

    Analyzer(source, plugins=[Probe("one"), Probe("two")]).compute()
    assert seen == [5, 5]



def events():
    return [
        {"id": "model", "kind": "model_response", "agent_id": "child",
         "source": {"native_model_id": "qwen",
                    "native_token_usage": {"input": 20, "output": 3, "cache": {"read": 0, "write": 0}}},
         "outputs": [{"id": "text", "kind": "text", "content": "62"}]},
    ]


def test_equivalent_response_join_is_explicitly_derived(tmp_path):
    _, _, capture = fixture(tmp_path)
    result = context_events(events(), capture)
    request = next(e for e in result if e["kind"] == "model_request")
    model = next(e for e in result if e["id"] == "model")
    assert request["source"]["call_id"] == "child"
    assert model["input_derivations"][request["outputs"][0]["id"]] == "protocol_derived"
    assert model["usage"] == {"prompt_tokens": 20, "completion_tokens": 3}
    assert "single provider call" in model["usage_scope"]
    assert "usage" not in request  # Only the native response owns the projected usage.


@pytest.mark.parametrize("field,value", [("native_model_id", "wrong"),
                                        ("native_token_usage", {"input": 999})])
def test_text_alone_cannot_join_context(tmp_path, field, value):
    _, _, capture = fixture(tmp_path)
    native = events()
    native[0]["source"][field] = value
    context_events(native, capture)
    assert not any(e["kind"] == "model_request" for e in native)


def test_duplicate_equivalent_requests_remain_unattributed(tmp_path):
    _, _, capture = fixture(tmp_path)
    capture["requests"][0]["usage"] = copy.deepcopy(capture["requests"][1]["usage"])
    native = context_events(events(), capture)
    assert not any(e["kind"] == "model_request" for e in native)


def test_tool_result_reaches_exact_receiving_context(tmp_path):
    _, _, capture = fixture(tmp_path)
    capture["requests"] = [capture["requests"][0]]
    row = capture["requests"][0]
    row["request"]["messages"] = [{"role": "tool", "tool_call_id": "tool-id", "content": "returned"}]
    row["response"] = {"tool_call_ids": ["next-tool"]}
    native = [
        {"id": "model", "kind": "model_response", "outputs": []},
        {"id": "tool", "kind": "tool_call", "call_id": "tool-id",
         "outputs": [{"id": "return", "kind": "tool_result", "content": "returned"}]},
        {"id": "next", "kind": "tool_call", "parent_id": "model", "call_id": "next-tool", "outputs": []},
    ]
    result = context_events(native, capture)
    assert next(e for e in result if e["kind"] == "model_request")["inputs"] == ["return"]



def test_rescore_uses_original_capture_without_double_charge(tmp_path):
    from alphadiana.scorer.numeric import NumericScorer
    source, _, _ = fixture(tmp_path)
    scorer = NumericScorer()
    scorer.setup({})
    rescored = source.rescore(scorer, output=tmp_path / "rescored.jsonl")
    report = Analyzer(rescored, plugins=[WorkflowMetrics()]).compute()["analyses"]["workflow"]
    summary = report["tables"]["summary"][0]
    assert summary["attempts"] == 1
    assert summary["total_input_tokens"] == 30
    assert summary["total_output_tokens"] == 5
    assert len(report["tables"]["requests"]) == 2



@pytest.mark.parametrize("recipient,connected", [("child", True), ("another-agent", False)])
def test_delegated_prompt_requires_exact_recipient_and_context(tmp_path, recipient, connected):
    _, _, capture = fixture(tmp_path)
    capture["requests"][1]["request"]["messages"] = [{"role": "user", "content": "solve this"}]
    native = events() + [{"id": "send", "kind": "message_send", "recipient": recipient,
                          "outputs": [{"id": "prompt", "content": "solve this"}]}]
    result = context_events(native, capture)
    request = next(e for e in result if e["kind"] == "model_request")
    assert ("prompt" in request["inputs"]) == connected
    if connected:
        assert request["input_derivations"]["prompt"] == "protocol_derived"



def test_generated_output_rejects_captured_zero_usage(tmp_path):
    source, record, capture = fixture(tmp_path)
    capture["requests"][1]["usage"] = {"prompt_tokens": 0, "completion_tokens": 0}
    source.path.with_suffix(".provider-capture.json").write_text(json.dumps(capture))
    assert captured_provider_usage(source, record).output_tokens is None
    row = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert row["total_output_tokens"] is None



def test_invalid_capture_cannot_publish_parent_only_total(tmp_path):
    source, _, capture = fixture(tmp_path)
    capture["result_sha256"] = "wrong"
    source.path.with_suffix(".provider-capture.json").write_text(json.dumps(capture))
    report = WorkflowMetrics().measure([source])
    row = report.tables["summary"][0]
    assert row["total_input_tokens"] is None
    assert row["total_output_tokens"] is None
    assert report.coverage["run"]["diagnostics"]



def test_request_timing_preserves_its_explicit_clock(tmp_path):
    _, _, capture = fixture(tmp_path)
    capture["requests"][1].update(started_at=10.0, ended_at=12.5, clock_domain="observer-clock")
    request = next(e for e in context_events(events(), capture) if e["kind"] == "model_request")
    assert request["duration_sec"] == 2.5
    assert request["clock_domain"] == "observer-clock"
    capture["requests"][1].pop("clock_domain")
    request = next(e for e in context_events(events(), capture) if e["kind"] == "model_request")
    assert "started_at" not in request



def test_reused_native_call_id_cannot_choose_one_event_by_order(tmp_path):
    _, _, capture = fixture(tmp_path)
    capture["requests"] = [capture["requests"][0]]
    capture["requests"][0]["response"] = {"tool_call_ids": ["reused"]}
    native = [
        {"id": "model-a", "kind": "model_response", "outputs": []},
        {"id": "model-b", "kind": "model_response", "outputs": []},
        {"id": "tool-a", "kind": "tool_call", "call_id": "reused", "parent_id": "model-a"},
        {"id": "tool-b", "kind": "tool_call", "call_id": "reused", "parent_id": "model-b"},
    ]
    result = context_events(native, capture)
    assert not any(e["kind"] == "model_request" for e in result)
    assert all(not e.get("source", {}).get("provider_call_id") for e in result)
