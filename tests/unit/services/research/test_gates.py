"""Gate decisions preserve critical cases, declared coverage and approved cuts."""

import json

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.gates import GateWorkspace


def run(root, identity, scores, *, expected=None):
    store = ResultStore(
        str(root),
        identity,
        run_metadata={"scorer_name": "exact_match", "scorer_config": {}},
    )
    for index, score in enumerate(scores):
        store.append(
            BenchmarkTask(f"task-{index}", "Same public task", "PRIVATE"),
            AgentResponse(answer="Output", raw_output="Output"),
            ScoreResult(bool(score), score, "PRIVATE", "Output"),
        )
    if not scores:
        (root / f"{identity}.jsonl").write_text("")
    count = len(scores) if expected is None else expected
    store.save_manifest(
        {
            "run_id": identity,
            "benchmark_name": "fixture",
            "scorer_name": "exact_match",
            "num_samples": 1,
            "expected_task_count": count,
            "expected_sample_count": count,
            "expected_task_ids": [f"task-{i}" for i in range(count)],
        }
    )


def policy(workspace, critical=None, approved=False):
    return workspace.save_policy(
        policy_id="guard",
        expected_version=0,
        content={
            "schema": "diana.gate-policy.v1",
            "name": "Guard",
            "minimum_coverage": 1,
            "maximum_regression": 0,
            "critical_cases": critical or [],
            "require_approved_baseline": approved,
        },
        request_id="policy",
    )


def evaluate(workspace, **kwargs):
    return workspace.evaluate_gate(
        policy={"id": "guard", "version": 1},
        baseline="baseline",
        candidate="candidate",
        **kwargs,
    )


def test_recorded_gate_monitoring_preserves_incomplete_and_known_zero(tmp_path):
    from alphadiana.services.research.monitoring import MonitoringWorkspace, empty_query

    run(tmp_path, "baseline", [1])
    run(tmp_path, "candidate", [0])
    run(tmp_path, "partial", [], expected=1)
    workspace = GateWorkspace(tmp_path)
    policy(workspace)
    arguments = {
        "policy": {"id": "guard", "version": 1},
        "baseline": "baseline",
        "candidate": "candidate",
        "request_id": "record",
    }
    first = workspace.record_gate(**arguments)
    assert workspace.record_gate(**arguments) == first
    workspace.record_gate(
        **{**arguments, "candidate": "partial", "request_id": "record-partial"}
    )
    result = MonitoringWorkspace(tmp_path).query_metrics(
        query={
            **empty_query("gate_decisions", "pass"),
            "breakdown": "state",
            "time_basis": "recorded",
        }
    )
    groups = {row["group"]: row["value"] for row in result["values"]}
    assert groups["quality_regression"] == 0
    assert groups["no_data"] is None
    assert result["coverage"]["measured"] == 1 and result["coverage"]["missing"] == 1
    assert result["state"] == "partial"
    (tmp_path / "candidate.jsonl").unlink()
    assert workspace.record_gate(**arguments) == first
    assert len(workspace.decisions()) == 2


def test_changed_declared_environment_cannot_reuse_an_ordinary_comparison(tmp_path):
    run(tmp_path, "baseline", [1])
    run(tmp_path, "candidate", [1])
    for run_id, image in [("baseline", "first"), ("candidate", "second")]:
        path = tmp_path / run_id / "run_manifest.json"
        manifest = json.loads(path.read_text())
        manifest["task_contract"] = {
            "environment": {
                "name": "fixture",
                "config": {"image": image},
                "configuration_state": "complete",
            }
        }
        path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="environment bindings"):
        GateWorkspace(tmp_path).comparison_gate(
            baseline="baseline", candidate="candidate"
        )


def test_critical_regression_cannot_hide_behind_aggregate_improvement(tmp_path):
    run(tmp_path, "baseline", [1, 0, 0])
    run(tmp_path, "candidate", [0, 1, 1])
    workspace = GateWorkspace(tmp_path)
    policy(workspace, ["task-0"])
    result = evaluate(workspace)
    assert result["comparison"]["mean_score_delta"] > 0
    assert result["state"] == "critical_regression" and result[
        "critical_regressions"
    ] == ["task-0"]
    assert result == evaluate(workspace)
    assert all(
        row["baseline_source"]["sha256"] for row in result["comparison"]["per_case"]
    )


def test_changed_private_task_input_cannot_pass_with_the_same_public_problem(tmp_path):
    run(tmp_path, "baseline", [1])
    run(tmp_path, "candidate", [1])
    path = tmp_path / "candidate.jsonl"
    record = json.loads(path.read_text())
    record["ground_truth"] = "DIFFERENT-PRIVATE-INPUT"
    path.write_text(json.dumps(record) + "\n")
    workspace = GateWorkspace(tmp_path)
    policy(workspace)
    with pytest.raises(ValueError, match="task/scorer inputs differ"):
        evaluate(workspace)


@pytest.mark.parametrize(
    "scores,expected,state",
    [
        ([1, 0], 2, "pass"),
        ([0, 0], 2, "quality_regression"),
        ([1], 2, "insufficient_coverage"),
        ([], 2, "no_data"),
    ],
)
def test_pass_regression_incomplete_and_no_data_are_distinct(
    tmp_path, scores, expected, state
):
    run(tmp_path, "baseline", [1, 0])
    run(tmp_path, "candidate", scores, expected=expected)
    workspace = GateWorkspace(tmp_path)
    policy(workspace)
    result = evaluate(workspace)
    assert result["state"] == state
    assert (
        result["exit_code"]
        == {
            "pass": 0,
            "quality_regression": 1,
            "insufficient_coverage": 2,
            "no_data": 2,
        }[state]
    )


def test_approved_baseline_is_explicit_and_detects_late_source_changes(tmp_path):
    run(tmp_path, "baseline", [1])
    run(tmp_path, "candidate", [1])
    workspace = GateWorkspace(tmp_path)
    policy(workspace, approved=True)
    assert evaluate(workspace)["state"] == "unapproved_baseline"
    baseline = workspace.approve_baseline(
        baseline_id="production",
        expected_version=0,
        run_id="baseline",
        request_id="approve",
    )
    selected = {"id": baseline["id"], "version": baseline["version"]}
    assert evaluate(workspace, approved_baseline=selected)["state"] == "pass"
    with (tmp_path / "baseline.jsonl").open("a") as stream:
        stream.write(json.dumps({"task_id": "late"}) + "\n")
    assert evaluate(workspace, approved_baseline=selected)["state"] == "stale_baseline"


def test_error_and_legacy_unknown_coverage_cannot_pass(tmp_path):
    run(tmp_path, "baseline", [1])
    run(tmp_path, "candidate", [1])
    workspace = GateWorkspace(tmp_path)
    policy(workspace)
    path = tmp_path / "candidate.jsonl"
    record = json.loads(path.read_text())
    record["error"] = {"type": "provider_error"}
    record["score_status"] = "agent_error"
    record["score"] = None
    path.write_text(json.dumps(record) + "\n")
    assert evaluate(workspace)["state"] == "execution_failure"
    run(tmp_path, "legacy", [1])
    legacy_manifest = tmp_path / "legacy" / "run_manifest.json"
    manifest = json.loads(legacy_manifest.read_text())
    for key in ["expected_sample_count", "expected_task_count", "expected_task_ids"]:
        manifest.pop(key)
    legacy_manifest.write_text(json.dumps(manifest))
    result = workspace.comparison_gate(baseline="baseline", candidate="legacy")
    with pytest.raises(ValueError, match="complete valid"):
        workspace.approve_baseline(
            baseline_id="legacy",
            expected_version=0,
            run_id="legacy",
            request_id="legacy-approve",
        )
    assert (
        result["state"] == "insufficient_coverage"
        and result["coverage_basis"] == "inferred_from_observed"
    )
