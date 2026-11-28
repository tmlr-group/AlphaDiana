"""Captured native SWE-agent responses remain distinct from their tool calls."""

import json
from pathlib import Path

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.inspection.graph import common_events
from alphadiana.analysis.workflow import WorkflowMetrics


def test_native_swe_model_turns_tools_and_measured_tokens(tmp_path):
    fixture = json.loads(Path("tests/fixtures/sweagent-native.json").read_text())
    record = fixture["record"]
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    record["artifact_manifest"] = {
        "local_artifact_root": "attempts/test/task",
        "files": {"workspace_files": {"sweagent_trajectory.json":
                  "attempts/test/task/workspace/sweagent_trajectory.json"}},
    }
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    native_path = source.artifact_root(record) / "attempts/test/task/workspace/sweagent_trajectory.json"
    native_path.parent.mkdir(parents=True)
    native_path.write_text(json.dumps(fixture["native_control_fixture"]))
    graph = source.information_flow(record)
    models = [n for n in graph["nodes"] if n.get("kind") == "model_response"]
    tools = [n for n in graph["nodes"] if n.get("kind") == "tool_call"]
    assert len(models) == 16
    assert fixture["service_counts"]["requests"] == 17
    assert sum(n.get("kind") == "control_event" for n in graph["nodes"]) == 1
    assert len(tools) == 16
    assert all(len(n["outputs"]) == 1 for n in tools)
    assert len({n["source"]["native_call_id"] for n in tools}) == 16
    assert any("provider_responses_not_retained_in_native_history" in str(d)
               for d in graph["coverage"]["diagnostics"])
    assert Artifacts(path).information_flow(record) == graph
    summary = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert summary["total_input_tokens"] == 193694
    assert summary["total_output_tokens"] == 1172
    assert summary["total_cost_usd"] is None
    assert summary["correct"] == 0


def test_standalone_tool_record_is_not_an_extra_model_response():
    events = common_events(
        {},
        {
            "trajectory": [
                {
                    "role": "assistant",
                    "type": "tool_use",
                    "id": "c",
                    "tool": "bash",
                    "input": {"command": "pwd"},
                }
            ]
        },
    )
    assert not any(event["kind"] == "model_response" for event in events)
    assert sum(event["kind"] == "tool_call" for event in events) == 1


def test_cost_exit_without_native_identity_is_not_counted_as_a_response(tmp_path):
    record = json.loads(Path("tests/fixtures/sweagent-native.json").read_text())["record"]
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    graph = Artifacts(path).information_flow(record)
    assert sum(n.get("kind") == "model_response" for n in graph["nodes"]) == 16
    assert sum(n.get("kind") == "assistant_event" for n in graph["nodes"]) == 1
    assert sum(n.get("kind") == "control_event" for n in graph["nodes"]) == 0
    assert any("native_exit_identity_unavailable" in str(d) for d in graph["coverage"]["diagnostics"])


def test_model_text_alone_does_not_establish_native_control():
    from alphadiana.harness.sweagent.evidence import native_events

    events = native_events({}, {"trajectory": [
        {"role": "assistant", "content": "Exit due to cost limit", "type": "message"}
    ]})
    assert events[0]["kind"] == "model_response"


def test_native_control_rejects_other_task_identity(tmp_path):
    from alphadiana.harness.sweagent.evidence import read_control
    import pytest

    fixture = json.loads(Path("tests/fixtures/sweagent-native.json").read_text())
    native = fixture["native_control_fixture"]
    native["replay_config"]["problem_statement"]["id"] = "another-task"
    path = tmp_path / "native.json"
    path.write_text(json.dumps(native))
    class BoundSource:
        def workspace_file(self, record, name):
            return path
    with pytest.raises(ValueError, match="identity mismatch"):
        read_control(BoundSource(), fixture["record"])
