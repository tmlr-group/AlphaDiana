"""Real native OpenClaw tool IDs survive import despite normalized ID loss."""

import json
from pathlib import Path

import pytest

from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.results.artifacts import Artifacts


@pytest.fixture
def native_run(tmp_path):
    capture = json.loads(
        Path("tests/fixtures/terminal-openclaw-native.json").read_text()
    )
    relative = "attempts/a/t/workspace/terminal_bench2/openclaw/session.jsonl"
    record = {
        "task_id": "t",
        "agent_name": "terminal_bench2_openclaw",
        "problem": capture["problem"],
        "metadata": {"session_id": capture["session_id"], "logprob_records": 1738},
        "artifact_manifest": {
            "local_artifact_root": "attempts/a/t",
            "files": {
                "session_trace": relative,
                "workspace_files": {
                    "/terminal_bench2/openclaw/session.jsonl": relative
                },
            },
        },
    }
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    native = source.artifact_root(record) / relative
    native.parent.mkdir(parents=True)
    native.write_text("\n".join(map(json.dumps, capture["events"])))
    return source, record, native, capture


def test_real_tools_and_returns_preserve_ids_and_zero_usage_is_unknown(native_run):
    source, record, _, _ = native_run
    graph = source.information_flow(record)
    models = [node for node in graph["nodes"] if node.get("kind") == "model_response"]
    tools = [node for node in graph["nodes"] if node.get("kind") == "tool_call"]
    assert len(models) == 12 and len(tools) == 11
    assert all(len(tool["outputs"]) == 1 for tool in tools)
    assert len({tool["source"]["native_call_id"] for tool in tools}) == 11
    assert graph["coverage"]["behavior_counts"]["tool_result"] == 11
    assert not any(node.get("usage") for node in models)
    assert set(graph["coverage"]["diagnostics"]) == {"native_zero_usage_unavailable"}
    assert Artifacts(source.path).information_flow(record) == graph
    summary = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert summary["total_output_tokens"] is None
    assert summary["total_input_tokens"] is None


@pytest.mark.parametrize("mutation", ["task", "session", "duplicate", "escape"])
def test_unbound_native_evidence_is_not_projected(native_run, mutation):
    source, record, native, capture = native_run
    if mutation == "task":
        record["problem"] = "different task"
    elif mutation == "session":
        record["metadata"]["session_id"] = "different session"
    elif mutation == "duplicate":
        rows = capture["events"]
        rows.append(next(row for row in rows if row.get("type") == "message"))
        native.write_text("\n".join(map(json.dumps, rows)))
    else:
        record["artifact_manifest"]["local_artifact_root"] = "attempts/other/task"
    graph = source.information_flow(record)
    assert not any(node.get("kind") == "tool_call" for node in graph["nodes"])
    assert any(
        "native_evidence_unavailable" in item
        for item in graph["coverage"]["diagnostics"]
    )
