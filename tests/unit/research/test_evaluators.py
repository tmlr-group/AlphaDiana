"""Managed scores reuse typed rubrics and the strict measurement projection."""

import json
import time

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.measurement.calibration import (
    CalibrationManifest,
    CalibrationSample,
    request_digest,
)
from alphadiana.research.evaluators import EvaluatorWorkspace
from alphadiana.research.executions import NativeExecutions
from alphadiana.results.store import ResultStore
from alphadiana.review import ReviewWorkspace
from alphadiana.scorer.base import ScoreResult


@pytest.fixture
def setup_rule(tmp_path, receiver):
    url, state = receiver
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public task", "PRIVATE-GOLD"),
        AgentResponse(
            answer="Output",
            raw_output="Output",
            trajectory=[
                {
                    "role": "assistant",
                    "content": {"text": "Output", "gold": "NESTED-GOLD"},
                }
            ],
        ),
        ScoreResult(False, 0, "PRIVATE-GOLD", "Output"),
    )
    rubric = ReviewWorkspace(tmp_path).put_rubric(
        definition={
            "name": "Completeness",
            "version": "1",
            "dimensions": [
                {
                    "name": "complete",
                    "type": "boolean",
                    "description": "Nonempty public answer",
                }
            ],
        },
        request_id="rubric",
    )
    workspace = EvaluatorWorkspace(tmp_path)
    workspace.save_connection(
        connection_id="local",
        expected_version=0,
        content={
            "name": "Local",
            "base_url": url,
            "model": "fixture",
            "allowed_models": ["fixture"],
            "credential_ref": "FIXTURE_KEY",
            "capabilities": {
                "stream": True,
                "tools": False,
                "structured_output": False,
            },
        },
        request_id="connection",
    )
    definition = {
        "name": "Complete",
        "kind": "builtin",
        "input_scope": "observation",
        "rubric_id": rubric["id"],
        "dimension": "complete",
        "protocol": {
            "dataset_revision": "a" * 40,
            "answer_type": "exactMatch",
            "scope": "development",
        },
        "program": {"operator": "nonempty", "argument": None},
        "connection": None,
    }
    rule = {
        "name": "Selected samples",
        "evaluator": {"id": "completeness", "version": 1},
        "run_ids": ["saved"],
        "filters": {},
        "sampling": {"rate": 1, "seed": "fixed"},
        "limit": 10,
        "max_calls": 1,
        "enabled": True,
    }
    return workspace, definition, rule, state


def save_rule(workspace, definition, rule):
    workspace.save_evaluator(
        evaluator_id="completeness",
        expected_version=0,
        content=definition,
        request_id="definition",
    )
    workspace.save_rule(
        rule_id="samples", expected_version=0, content=rule, request_id="rule"
    )


def test_builtin_scores_are_typed_source_bound_and_reused(setup_rule):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    original = (workspace.root / "saved.jsonl").read_bytes()
    preview = workspace.preview_rule(rule_id="samples", version=1)
    assert preview["selected"] == 1 and preview["new_provider_calls"] == 0
    result = workspace.run_rule(rule_id="samples", version=1, request_id="run")
    score = result["evaluations"][0]["content"]
    assert score["score"] == {"state": "present", "value": True}
    assert score["source"] == preview["sources"][0] and score["request_digest"]
    assert "PRIVATE-GOLD" not in json.dumps(result) and "NESTED-GOLD" not in json.dumps(
        result
    )
    repeated = workspace.run_rule(
        rule_id="samples", version=1, mode="live", request_id="run-live"
    )
    assert repeated["evaluations"][0]["id"] == result["evaluations"][0]["id"]
    assert repeated["preview"]["cached"] == 1 and not state["calls"]
    assert (workspace.root / "saved.jsonl").read_bytes() == original


def test_saved_evaluator_scores_feed_monitoring_without_new_calls(setup_rule):
    from alphadiana.research.monitoring import MonitoringWorkspace, empty_query

    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    workspace.run_rule(rule_id="samples", version=1, request_id="run")
    query = {
        **empty_query("evaluator_scores", "value"),
        "rubric_id": definition["rubric_id"],
        "dimension": definition["dimension"],
        "time_basis": "recorded",
        "breakdown": "evaluator",
    }
    metrics = MonitoringWorkspace(workspace.root).query_metrics(query=query)
    assert metrics["values"][0]["value"] == 1
    assert metrics["sources"][0]["source"] == workspace.scores()[0]["content"]["source"]
    assert metrics["sources"][0]["definition"]["version"] == 1
    assert metrics["state"] == "complete" and not state["calls"]


def test_equal_definition_content_does_not_alias_a_distinct_version(setup_rule):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    first = workspace.run_rule(rule_id="samples", version=1, request_id="first")
    workspace.save_evaluator(
        evaluator_id="completeness",
        expected_version=1,
        content=definition,
        request_id="definition-v2",
    )
    workspace.save_rule(
        rule_id="samples",
        expected_version=1,
        content={**rule, "evaluator": {"id": "completeness", "version": 2}},
        request_id="rule-v2",
    )
    second = workspace.run_rule(rule_id="samples", version=2, request_id="second")
    assert first["evaluations"][0]["id"] != second["evaluations"][0]["id"]
    assert second["evaluations"][0]["content"]["definition"]["version"] == 2
    assert not state["calls"]


def test_llm_evaluator_uses_core_and_preserves_invalid_or_typed_output(setup_rule):
    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm",
        program="Assess whether the solver answer is nonempty.",
        connection={"id": "local", "version": 1},
    )
    save_rule(workspace, definition, rule)
    state["reply"] = '{"state":"present","value":true}'
    prepared = workspace.run_rule(
        rule_id="samples",
        version=1,
        limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id="prepare",
    )
    runtime = NativeExecutions(
        workspace.root, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(
            execution_id=prepared["execution"]["id"], request_id="start"
        )
        until = time.monotonic() + 10
        while time.monotonic() < until:
            execution = runtime.get_execution(execution_id=prepared["execution"]["id"])
            if execution["status"] not in {"prepared", "queued", "running"}:
                break
            time.sleep(0.02)
        assert execution["status"] == "completed", execution.get("error")
        assert workspace.scores()[0]["content"]["score"] == {
            "state": "present",
            "value": True,
        }
        assert len(state["calls"]) == 1
        assert "PRIVATE-GOLD" not in json.dumps(state["calls"])
        cached = workspace.run_rule(rule_id="samples", version=1, request_id="reuse")
        assert cached["execution"] is None and len(state["calls"]) == 1
    finally:
        runtime.close()


def test_scope_sampling_budget_and_unadmitted_host_code(setup_rule):
    workspace, definition, rule, _ = setup_rule
    definition["program"] = {
        "operator": "python",
        "argument": 'open("/tmp/unsafe","w")',
    }
    with pytest.raises(ValueError, match="sandbox"):
        workspace.save_evaluator(
            evaluator_id="bad", expected_version=0, content=definition, request_id="bad"
        )
    definition["program"] = {"operator": "nonempty", "argument": None}
    save_rule(workspace, definition, rule)
    source = workspace.preview_rule(rule_id="samples", version=1)["sources"][0]
    single = workspace._input(source, definition)
    trajectory = workspace._input(source, {**definition, "input_scope": "trajectory"})
    assert not single.solver_trajectory and trajectory.solver_trajectory
    assert request_digest(single) != request_digest(trajectory)
    rule["sampling"]["rate"] = 0
    workspace.save_rule(
        rule_id="none", expected_version=0, content=rule, request_id="none"
    )
    assert workspace.preview_rule(rule_id="none", version=1)["selected"] == 0


def test_calibration_reuses_frozen_manifest_and_rejects_cross_split_items(setup_rule):
    workspace, definition, rule, _ = setup_rule
    definition["protocol"]["scope"] = "calibration"
    save_rule(workspace, definition, rule)
    source = workspace.preview_rule(rule_id="samples", version=1)["sources"][0]
    request = workspace._input(source, definition)
    sample = CalibrationSample(
        request.sample_id,
        request.item_id,
        request_digest(request),
        True,
        "normalized_exact",
    )
    manifest = CalibrationManifest("a" * 40, (sample,), ())
    with pytest.raises(ValueError, match="overlap"):
        CalibrationManifest(
            "a" * 40,
            (sample,),
            (
                CalibrationSample(
                    "other", request.item_id, "b" * 64, False, "normalized_exact"
                ),
            ),
        )
    with pytest.raises(ValueError, match="CalibrationManifest"):
        workspace.run_rule(rule_id="samples", version=1, request_id="missing")
    saved = workspace.save_calibration(
        manifest=manifest.to_dict(), request_id="calibration"
    )
    result = workspace.run_rule(
        rule_id="samples",
        version=1,
        calibration_id=saved["id"],
        request_id="calibrated",
    )
    assert result["evaluations"][0]["content"]["score"]["value"] is True
