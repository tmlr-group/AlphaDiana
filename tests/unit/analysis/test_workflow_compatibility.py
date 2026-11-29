"""Offline graph isolation and exact execution selection regressions."""
import json
from pathlib import Path

import pytest

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.inspection.graph import build_information_flow
from alphadiana.services.evaluation.data_loader import DataLoader
from tests.unit.analysis.test_workflow import record, source


@pytest.mark.parametrize("payload", [[], [1], "invalid", 3])
def test_malformed_optional_sidecar_preserves_result(tmp_path, payload):
    artifacts = source(tmp_path, [record()])
    row = artifacts.records()[0]
    path = artifacts.store.artifacts_dir / "damaged.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))
    row["artifact_manifest"] = {"files": {"workflow_evidence": "damaged.json"}}
    original = json.dumps(row, sort_keys=True)
    graph = artifacts.information_flow(row)
    assert graph["nodes"][1]["status"] == "valid_scored"
    assert graph["nodes"][2]["content"] == "1"
    assert any("evidence_unavailable" in d for d in graph["coverage"]["diagnostics"])
    assert json.dumps(row, sort_keys=True) == original

@pytest.mark.parametrize("field", ["request_messages", "reasoning_trajectory", "trajectory"])
def test_nullable_legacy_sequences_are_readable(field):
    row = record()
    row[field] = None
    graph = build_information_flow(row)
    assert graph["nodes"][2]["content"] == "1"

@pytest.mark.parametrize("field", ["request_messages", "reasoning_trajectory", "trajectory"])
def test_malformed_sequence_is_diagnostic_not_graph_failure(field):
    row = record()
    row[field] = 42
    graph = build_information_flow(row)
    assert any(field in d for d in graph["coverage"]["diagnostics"])
    assert graph["nodes"][2]["content"] == "1"

def test_invalid_adapter_kind_is_isolated():
    graph = build_information_flow(record(), adapter=lambda r,e:[{"id":"bad","kind":[]}])
    assert len(graph["nodes"]) == 3
    assert any("projection_failed" in d for d in graph["coverage"]["diagnostics"])

def test_legacy_attempt_index_selects_matching_graph(tmp_path):
    first, second = record(execution="first",correct=False),record(execution="second")
    first["predicted"] = "wrong"
    source(tmp_path,[first,second])
    loader = DataLoader(str(tmp_path))
    rows = loader.get_workflow("run")["tables"]["attempts"]
    assert [r["execution_index"] for r in rows] == [0,1]
    for index, answer in [(0,"wrong"),(1,"1")]:
        graph = loader.get_information_flow("run","t",execution_index=index)
        assert next(n["content"] for n in graph["nodes"] if n["id"]=="output") == answer
    assert loader.get_information_flow("run","other",execution_index=0) is None
    assert loader.get_information_flow("run","t",execution_index=5) is None

def test_rescore_graph_can_open_original_failed_attempt(tmp_path):
    from alphadiana.results.store import ResultStore
    from alphadiana.benchmarks.base import BenchmarkTask
    from alphadiana.harness.base import AgentResponse
    from alphadiana.scorer.base import ScoreResult
    from alphadiana.scorer.numeric import NumericScorer
    store=ResultStore(str(tmp_path),"origin")
    task=BenchmarkTask("t","Return 1","1")
    store.append_error(task,error={"error_type":"provider_error"},response=AgentResponse(None,token_usage={"completion_tokens":4}))
    store.append(task,AgentResponse("1",token_usage={"completion_tokens":6}),ScoreResult(True,1,"1","1"))
    rescored=Artifacts(Path(store.path)).rescore(NumericScorer())
    loader=DataLoader(str(rescored.path.parent))
    rows=loader.get_workflow(rescored.path.stem)["tables"]["attempts"]
    assert len(rows)==2
    graph=loader.get_information_flow(rescored.path.stem,"t",attempt_id=rows[0]["attempt_id"])
    assert graph is not None
    assert graph["nodes"][1]["status"]==rows[0]["score_status"]




def test_opencode_nonobject_session_row_is_rejected(tmp_path):
    from alphadiana.harness.opencode.event_evidence import read_session

    native = tmp_path / "session.jsonl"
    native.write_text("42\n")
    prompt = tmp_path / "prompt"
    prompt.write_text("task")

    class Source:
        def file(self,row,key):
            return native if key=="opencode_output" else prompt
    row={"agent_name":"opencode","problem":"task","artifact_manifest":{"files":{"opencode_output":"session.jsonl"}}}
    with pytest.raises(ValueError,match="rows must be objects"):
        read_session(Source(),row)


def test_rescore_preserves_verified_external_usage(tmp_path):
    import hashlib
    from alphadiana.scorer.numeric import NumericScorer
    from alphadiana.analysis.workflow import WorkflowMetrics

    row = record()
    row["token_usage"] = {}
    row["ground_truth"] = "1"
    original=source(tmp_path,[row])
    original.path.with_suffix(".workflow-usage.json").write_text(json.dumps({
        "schema_version":1,"scope":"exclusive_service_single_attempt",
        "result_sha256":hashlib.sha256(original.path.read_bytes()).hexdigest(),
        "execution_id":"e","task_id":"t","complete":True,
        "input_tokens":23,"output_tokens":17,"requests":1,
    }))
    rescored=original.rescore(NumericScorer(),output=tmp_path/"rescored/rescored.jsonl")
    again=rescored.rescore(NumericScorer(),output=tmp_path/"again/again.jsonl")
    for artifacts in [original,rescored,again]:
        report=WorkflowMetrics().measure([artifacts])
        summary=report.tables["summary"][0]
        assert summary["attempts"]==1
        assert summary["total_input_tokens"]==23
        assert summary["total_output_tokens"]==17
        from alphadiana.analysis.measurements import measured_usage
        assert measured_usage(artifacts, artifacts.records()[0]).output_tokens==17
    ledger=original.path.with_suffix(".workflow-usage.json")
    payload = json.loads(ledger.read_text())
    payload["result_sha256"] = "wrong"
    ledger.write_text(json.dumps(payload))
    report=WorkflowMetrics().measure([again])
    assert report.tables["summary"][0]["total_output_tokens"] is None
    assert report.coverage[again.path.stem]["diagnostics"]


@pytest.mark.parametrize("protected", ["audit", "continuous", "both"])
def test_observation_and_continuous_guards_preserve_unscored_timeout(protected):
    from alphadiana.results.status import (
        is_legacy_timeout_zero_record,
        normalize_legacy_timeout_zero_record,
    )
    row = {
        "task_id": "timeout",
        "score": None,
        "correct": None,
        "error": {"error_type": "timeout"},
    }
    assert is_legacy_timeout_zero_record(row)
    if protected in {"audit", "both"}:
        row["metadata"] = {"request_audit_status": "invalid"}
    if protected in {"continuous", "both"}:
        row["score_contract"] = {
            "schema_version": 1,
            "kind": "continuous",
            "primary_metric": "recall_at_budget",
        }
    before = json.dumps(row, sort_keys=True)
    assert not is_legacy_timeout_zero_record(row)
    normalized = normalize_legacy_timeout_zero_record(row)
    assert normalized["score"] is None and normalized["correct"] is None
    assert json.dumps(row, sort_keys=True) == before


@pytest.mark.parametrize("value", [0.0, 0.4, 1.0])
def test_continuous_workflow_keeps_resource_cost_without_binary_zero(value, tmp_path):
    from tests.unit.results.test_continuous_scores import CONTRACT
    from alphadiana.analysis.workflow import WorkflowMetrics
    row = record()
    row.update(correct=None, score=value, score_metadata={
        "score_contract": CONTRACT, "metrics": {"recall_at_budget": value}})
    artifacts = source(tmp_path, [row])
    artifacts.store.save_manifest({**artifacts.store.load_manifest(), "score_contract": CONTRACT})
    report = WorkflowMetrics().measure([artifacts])
    summary = report.tables["summary"][0]
    assert summary["score_kind"] == "continuous"
    assert summary["correct"] is summary["accuracy"] is summary["correct_per_sec"] is None
    assert summary["output_tokens_per_correct"] is None
    assert summary["total_input_tokens"] == summary["total_output_tokens"] == 10
    window = report.tables["windows"][0]
    assert window["coverage_complete"] is True
    assert window["correct"] is window["correct_per_sec"] is None
    costs = {row["outcome"]: row for row in report.tables["outcomes"]}
    assert costs["scored"]["attempts"] == 1
    assert costs["scored"]["total_output_tokens"] == 10
    assert costs["incorrect"]["attempts"] == costs["unscored"]["attempts"] == 0
