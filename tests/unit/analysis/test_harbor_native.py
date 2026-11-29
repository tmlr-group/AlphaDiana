"""Real Terminus2 ATIF excerpt, with batch attribution and evidence rejection."""

import json
from pathlib import Path

import pytest

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.inspection.graph import build_information_flow


def test_terminus_owner_reads_saved_harbor_evidence(native_run):
    from alphadiana.harness.terminus2.evidence import native_events, read_trajectory

    source, record, capture, _ = native_run
    trajectory, provenance = read_trajectory(source, record)
    assert trajectory == capture["trajectory"]
    assert provenance["kind"] == "native_harbor_atif"
    events = native_events(record, {
        "harbor_native": trajectory,
        "harbor_provenance": provenance,
    })
    assert any(event["kind"] == "tool_batch" for event in events)


@pytest.fixture
def native_run(tmp_path):
    capture = json.loads(Path("tests/fixtures/harbor-terminal-native.json").read_text())
    record = capture["record"]
    record.update(correct=False, score=0, score_status="valid_scored")
    prefix = "attempts/first/task"
    record["artifact_manifest"] = {
        "local_artifact_root": prefix,
        "files": {"workspace_files": {
            name: prefix + "/" + name
            for name in ("harbor_result.json", "harbor_trajectory.json")
        }},
    }
    path = tmp_path / "terminal.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    root = source.artifact_root(record) / prefix
    root.mkdir(parents=True)
    (root / "harbor_result.json").write_text(json.dumps(capture["result"]))
    native = root / "harbor_trajectory.json"
    native.write_text(json.dumps(capture["trajectory"]))
    return source, record, capture, native


def test_real_terminal_feedback_belongs_to_batch_not_individual_commands(native_run):
    source, record, capture, _ = native_run
    graph = source.information_flow(record)
    tools = [n for n in graph["nodes"] if n.get("kind") == "tool_call"]
    batches = [n for n in graph["nodes"] if n.get("kind") == "tool_batch"]
    assert len(tools) == sum(len(s.get("tool_calls", [])) for s in capture["trajectory"]["steps"])
    assert len(batches) == 2
    assert all(t["inputs"] and not t["outputs"] and t["source"]["native_call_id"] for t in tools)
    assert all(b["inputs"] and b["outputs"] for b in batches)
    assert {t["parent_id"] for t in tools} == {b["id"] for b in batches}
    assert set(graph["coverage"]["diagnostics"]) == {"terminal_feedback_is_batch_scoped"}
    assert not any(e["kind"] == "control" for e in graph["edges"])
    reopened = Artifacts(source.path)
    assert reopened.information_flow(reopened.records()[0]) == graph


@pytest.mark.parametrize("fault", ["task", "prompt", "cross_attempt", "duplicate_step", "schema", "shape"])
def test_harbor_rejects_unbound_or_ambiguous_evidence(native_run, fault):
    source, record, capture, path = native_run
    raw = capture["trajectory"]
    if fault == "task":
        record["task_metadata"]["task_dir"] = "/another/task"
    elif fault == "prompt":
        record["problem"] = "unrelated problem"
    elif fault == "cross_attempt":
        record["artifact_manifest"]["local_artifact_root"] = "attempts/second/task"
    elif fault == "duplicate_step":
        raw["steps"][-1]["step_id"] = raw["steps"][1]["step_id"]
    elif fault == "schema":
        raw["schema_version"] = "unknown"
    else:
        raw["agent"] = []
    path.write_text(json.dumps(raw))
    graph = source.information_flow(record)
    assert any("native_evidence_unavailable" in d for d in graph["coverage"]["diagnostics"])
    assert not any(n.get("kind") == "tool_batch" for n in graph["nodes"])


def test_normalized_tool_result_is_consumed_once():
    graph = build_information_flow({"task_id": "t", "trajectory": [
        {"role": "assistant", "tool_calls": [{"id": "c", "tool": "bash", "input": "pwd"}]},
        {"role": "tool", "type": "tool_result", "content": "/app", "tool_results": [
            {"tool_use_id": "c", "content": "/app"}
        ]},
    ]})
    assert not graph["coverage"]["diagnostics"]
    tools = [n for n in graph["nodes"] if n.get("kind") == "tool_call"]
    assert len(tools) == 1 and len(tools[0]["outputs"]) == 1


def test_failed_native_request_audit_is_not_reclassified_as_timeout_score(tmp_path):
    from alphadiana.results.status import infer_score_status, is_legacy_timeout_zero_record

    row = {
        "task_id": "tb2_db-wal-recovery", "benchmark_name": "terminal_bench2",
        "agent_name": "terminal_bench2_pi_harbor", "score_status": "valid_scored",
        "score": None, "correct": None, "finish_reason": "timeout",
        "error": {"error_type": "HarborTrialError", "error": "Pi request provenance validation failed"},
        "metadata": {
            "request_audit_status": "invalid", "verifier_status": "ok",
            "verifier_reward_observed": True, "verifier_reward": 0.0,
            "native_exception": {"exception_type": "AgentTimeoutError"},
        },
    }
    assert not is_legacy_timeout_zero_record(row)
    assert infer_score_status(row) == "runtime_error"
    path = tmp_path / "failed.jsonl"
    path.write_text(json.dumps(row) + "\n")
    reopened = Artifacts(path).records()[0]
    assert reopened["score_status"] == "runtime_error"
    assert reopened["score"] is None and reopened["correct"] is None
    assert reopened["error"] == row["error"]
