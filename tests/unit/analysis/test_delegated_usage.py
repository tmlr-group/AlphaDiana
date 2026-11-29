"""Parent-only native usage is a lower bound for delegated workflows."""

import hashlib
import json
from pathlib import Path

import pytest

from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.results.artifacts import Artifacts


def parent_trace(tmp_path, persisted, agent_name="opencode"):
    captured = json.loads(Path("tests/fixtures/aime-opencode-native.json").read_text())
    row = captured["record"]
    row["agent_name"] = agent_name
    row["metadata"]["execution_id"] = "constructed-delegation"
    row["token_usage"] = {"prompt_tokens": 777, "completion_tokens": 888} if persisted else {}
    prefix = "attempts/parent/task"
    row["artifact_manifest"] = {"local_artifact_root": prefix, "files": {
        "opencode_output": prefix + "/opencode_output.jsonl",
        "prompt_text": prefix + "/prompt.txt",
    }}
    events = captured["events"]
    session = events[0]["sessionID"]
    events.append({"type": "tool_use", "sessionID": session, "part": {
        "id": "constructed-delegation", "sessionID": session,
        "tool": "task", "state": {"metadata": {"sessionId": "constructed-child"}},
    }})
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(row) + "\n")
    source = Artifacts(path)
    root = source.artifact_root(row) / prefix
    root.mkdir(parents=True)
    (root / "opencode_output.jsonl").write_text("\n".join(map(json.dumps, events)))
    (root / "prompt.txt").write_text(row["problem"])
    return source, row


@pytest.mark.parametrize("agent_name", ["opencode", "swebench_docker", "future_native_wrapper"])
@pytest.mark.parametrize("persisted", [False, True])
def test_parent_tokens_are_not_complete_workflow_totals(tmp_path, persisted, agent_name):
    source, _ = parent_trace(tmp_path, persisted, agent_name)
    report = WorkflowMetrics().measure([source])
    row = report.tables["summary"][0]
    assert row["total_input_tokens"] is None
    assert row["total_output_tokens"] is None
    assert row["observed_input_tokens"] == 60292
    assert row["observed_output_tokens"] == 4915
    assert row["output_tokens_per_correct"] is None
    assert report.tables["attempts"][0]["usage_provenance"]["missing"] == "delegated_child_usage_not_captured"


def test_complete_exclusive_service_ledger_can_cover_children(tmp_path):
    source, row = parent_trace(tmp_path, True)
    source.path.with_suffix(".workflow-usage.json").write_text(json.dumps({
        "schema_version": 1, "scope": "exclusive_service_single_attempt",
        "result_sha256": hashlib.sha256(source.path.read_bytes()).hexdigest(),
        "execution_id": row["metadata"]["execution_id"], "task_id": row["task_id"],
        "complete": True, "input_tokens": 90000, "output_tokens": 7000, "requests": 8,
    }))
    report = WorkflowMetrics().measure([source])
    summary = report.tables["summary"][0]
    assert summary["total_input_tokens"] == 90000
    assert summary["total_output_tokens"] == 7000
