"""Captured OpenCode 1.3.2 db-wal-recovery events, A800 2026-10-30."""

import hashlib
import json
from pathlib import Path

import pytest

from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.results.artifacts import Artifacts


@pytest.fixture
def native_run(tmp_path):
    capture = json.loads(
        Path("tests/fixtures/terminal-opencode-native.json").read_text(encoding="utf-8")
    )
    record = capture["record"]
    record.update(correct=False, score=0, score_status="valid_scored")
    prefix = "attempts/first/task"
    names = ["opencode_session.jsonl", "TASK.md"]
    record["artifact_manifest"] = {
        "local_artifact_root": prefix,
        "files": {
            "workspace_files": {
                "/terminal_bench2/opencode/" + name: prefix + "/" + name
                for name in names
            }
        },
    }
    path = tmp_path / "terminal.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    root = source.artifact_root(record) / prefix
    root.mkdir(parents=True)
    (root / "TASK.md").write_text(record["problem"], encoding="utf-8")
    native = root / names[0]
    native.write_text("\n".join(map(json.dumps, capture["events"])), encoding="utf-8")
    return source, record, capture["events"], native


def test_captured_terminal_usage_and_graph_reconcile_service(native_run):
    source, record, _, _ = native_run
    summary = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert (summary["total_input_tokens"], summary["total_output_tokens"]) == (
        90377,
        651,
    )
    graph = source.information_flow(record)
    assert not graph["coverage"]["diagnostics"]
    tools = [n for n in graph["nodes"] if n.get("kind") == "tool_call"]
    models = [n for n in graph["nodes"] if n.get("kind") == "model_response"]
    assert len(tools) == 8 and len(models) == 6
    assert all(
        n["outputs"] and n["inputs"] and n["source"]["native_event_id"] for n in tools
    )
    assert sum(n["usage"]["output"] for n in models) == 651
    assert not any(e["kind"] == "control" for e in graph["edges"])


@pytest.mark.parametrize("fault", ["prompt", "session", "cross_attempt", "truncated"])
def test_terminal_usage_never_accepts_unbound_or_partial_session(native_run, fault):
    source, record, rows, path = native_run
    if fault == "prompt":
        path.with_name("TASK.md").write_text("another task")
    elif fault == "session":
        rows[-1]["sessionID"] = "other-session"
    elif fault == "cross_attempt":
        record["artifact_manifest"]["local_artifact_root"] = "attempts/second/task"
        source.path.write_text(json.dumps(record) + "\n")
    else:
        rows.pop()
    path.write_text("\n".join(map(json.dumps, rows)))
    summary = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert summary["total_input_tokens"] is None
    assert summary["total_output_tokens"] is None
    if fault != "truncated":
        assert source.information_flow(record)["coverage"]["diagnostics"]


def test_duplicate_tool_identity_does_not_publish_false_graph(native_run):
    source, record, rows, path = native_run
    calls = [r for r in rows if r["type"] == "tool_use"]
    calls[1]["part"]["callID"] = calls[0]["part"]["callID"]
    path.write_text("\n".join(map(json.dumps, rows)))
    graph = source.information_flow(record)
    assert graph["coverage"]["diagnostics"]
    assert not any(n.get("kind") == "tool_call" for n in graph["nodes"])


@pytest.mark.parametrize(
    "fault", [None, "wrong_digest", "wrong_execution", "partial", "extra_attempt"]
)
def test_external_single_attempt_ledger_binding(tmp_path, fault):
    record = {
        "task_id": "t",
        "agent_name": "terminal_bench2_docker",
        "metadata": {"execution_id": "e"},
    }
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    ledger = {
        "schema_version": 1,
        "scope": "exclusive_service_single_attempt",
        "complete": True,
        "execution_id": "e",
        "task_id": "t",
        "input_tokens": 11416,
        "output_tokens": 613,
        "requests": 10,
        "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    if fault == "wrong_digest":
        ledger["result_sha256"] = "incorrect"
    elif fault == "wrong_execution":
        ledger["execution_id"] = "other"
    elif fault == "partial":
        ledger.pop("input_tokens")
    elif fault == "extra_attempt":
        path.write_text(path.read_text() * 2)
        ledger["result_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".workflow-usage.json").write_text(json.dumps(ledger))
    summary = WorkflowMetrics().measure([Artifacts(path)]).tables["summary"][0]
    assert summary["total_output_tokens"] == (613 if fault is None else None)
    assert summary["total_input_tokens"] == (11416 if fault is None else None)


def test_direct_terminal_graph_retains_batch_output_without_false_splitting():
    from alphadiana.results.inspection.graph import build_information_flow

    graph = build_information_flow(
        {
            "task_id": "t",
            "agent_name": "terminal_bench2_docker",
            "trajectory": [
                {"role": "assistant", "content": "$ echo hello\n$ echo world"},
                {
                    "role": "user",
                    "content": "$ echo hello\nhello\n$ echo world\nworld\n$ not-another-command",
                },
            ],
        }
    )
    batches = [n for n in graph["nodes"] if n.get("kind") == "tool_batch"]
    assert len(batches) == 1 and batches[0]["inputs"]
    assert "not-another-command" in batches[0]["outputs"][0]["content"]
    assert graph["coverage"]["diagnostics"] == ["terminal_request_context_contract_unverified"]
    assert "model_request" not in graph["coverage"]["behavior_counts"]


@pytest.mark.parametrize(
    "captured,ledger,expected",
    [(16384, True, (7473, 16384)), (16384, False, (None, None)), (0, False, (0, 0))],
)
def test_placeholder_zero_usage_cannot_erase_captured_generation(
    tmp_path, captured, ledger, expected
):
    record = {
        "task_id": "t",
        "agent_name": "openclaw",
        "score": 0,
        "correct": False,
        "score_status": "valid_scored",
        "finish_reason": "length",
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0},
        "metadata": {"execution_id": "e", "logprob_records": captured},
    }
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    if ledger:
        path.with_suffix(".workflow-usage.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "scope": "exclusive_service_single_attempt",
                    "complete": True,
                    "execution_id": "e",
                    "task_id": "t",
                    "input_tokens": 7473,
                    "output_tokens": 16384,
                    "requests": 1,
                    "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
        )
    measured = WorkflowMetrics().measure([Artifacts(path)])
    summary = measured.tables["summary"][0]
    assert (summary["total_input_tokens"], summary["total_output_tokens"]) == expected
    provenance = measured.tables["attempts"][0]["usage_provenance"]
    if captured:
        assert (
            provenance["persisted_usage_rejected"]
            == "zero_usage_conflicts_with_captured_output"
        )


def test_native_session_zero_usage_conflicts_with_captured_generation(tmp_path):
    from alphadiana.analysis.measurements import MeasuredUsage, measured_usage

    record = {"metadata": {"logprob_records": 16384}}
    path = tmp_path / "native.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)

    def native_zero(source, record):
        return MeasuredUsage(0, {"source": "openclaw_session"})

    result = measured_usage(source, record, extractors=(native_zero,))
    assert result.output_tokens is None
    assert (
        result.provenance["persisted_usage_rejected"]
        == "zero_usage_conflicts_with_captured_output"
    )
