"""Workflow accounting fixtures are constructed, not model benchmark results."""

import json
from pathlib import Path

from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.inspection.graph import build_information_flow, related_nodes
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


def record(
    task="t", execution="e", start=0, end=2, correct=True, tokens=10, window="w"
):
    return {
        "task_id": task,
        "sample_index": 0,
        "problem": "Return 1",
        "predicted": "1",
        "correct": correct,
        "score": int(correct),
        "agent_name": "future_harness",
        "token_usage": {"prompt_tokens": tokens, "completion_tokens": tokens},
        "metadata": {
            "execution_id": execution,
            "workflow_observation": {
                "window_id": window,
                "started_at": start,
                "ended_at": end,
                "duration_sec": end - start,
            },
        },
    }


def source(tmp_path, records, duration=4, cohort=None, name="run", windows=None):
    path = tmp_path / f"{name}.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    keys = sorted({(r["task_id"], r.get("sample_index", 0)) for r in records})
    artifacts = Artifacts(path)
    artifacts.store.save_manifest(
        {
            "expected_sample_count": len(keys),
            "num_samples": 1,
            "workflow_windows": windows
            if windows is not None
            else [
                {
                    "window_id": "w",
                    "cohort": cohort or keys,
                    "duration_sec": duration,
                    "complete": True,
                }
            ],
        }
    )
    return artifacts


def test_parallel_work_is_not_elapsed_time(tmp_path):
    serial = source(
        tmp_path, [record("a", "a", 0, 2), record("b", "b", 2, 4)], name="serial"
    )
    parallel = source(
        tmp_path,
        [record("a", "a", 0, 2), record("b", "b", 0, 2)],
        duration=2,
        name="parallel",
    )
    report = WorkflowMetrics().measure([serial, parallel])
    a, b = report.tables["summary"]
    assert a["total_output_tokens"] == b["total_output_tokens"] == 20
    assert a["correct_per_sec"] == 0.5
    assert b["correct_per_sec"] == 1


def test_failure_retry_rescore_and_backoff(tmp_path):
    failed = record(execution="failed", start=0, end=2, correct=False, tokens=4)
    failed["error"] = {"error_type": "provider_error", "message": "failed"}
    final = record(execution="success", start=5, end=8, tokens=6)
    rescored = {**final, "rescoring": {"source": "prior"}}
    report = WorkflowMetrics().measure(
        [source(tmp_path, [failed, final, rescored], duration=8)]
    )
    row = report.tables["summary"][0]
    assert row["attempts"] == 2 and row["retries"] == 1
    assert row["total_output_tokens"] == 10 and row["output_tokens_per_correct"] == 10
    assert row["sample_latency_p50_sec"] == 8
    assert row["correct_per_sec"] == 1 / 8


def test_unknown_zero_and_incomplete_cohort(tmp_path):
    failed = record(correct=False, tokens=0)
    failed.pop("metadata")
    failed["token_usage"].pop("prompt_tokens")
    report = WorkflowMetrics().measure(
        [source(tmp_path, [failed], cohort=[["t", 0], ["missing", 0]])]
    )
    row = report.tables["summary"][0]
    assert row["total_input_tokens"] is None
    assert row["total_output_tokens"] == 0
    assert row["output_tokens_per_correct"] is None
    assert row["sample_latency_p95_sec"] is None
    assert row["correct_per_sec"] is None


def test_resume_does_not_charge_old_success_to_new_window(tmp_path):
    rows = [record("old", "old", window="old"), record("new", "new", window="new")]
    windows = [
        {"window_id": w, "cohort": [[w, 0]], "duration_sec": 2, "complete": True}
        for w in ("old", "new")
    ]
    report = WorkflowMetrics().measure([source(tmp_path, rows, windows=windows)])
    assert report.tables["summary"][0]["correct_per_sec"] is None
    assert [w["correct_per_sec"] for w in report.tables["windows"]] == [0.5, 0.5]


def test_retained_real_tool_fixture_and_retry_archival(tmp_path):
    fixture = Path(__file__).parents[2] / "fixtures/opencode-1.3.2-tool-turn.json"
    trajectory = json.loads(fixture.read_text())
    store = ResultStore(
        str(tmp_path), "captured", run_metadata={"agent_name": "opencode"}
    )
    task = BenchmarkTask("t", "Print ready", "ready")
    response = AgentResponse(answer="ready", trajectory=trajectory)
    store.append(task, response, ScoreResult(True, 1, "ready", "ready"))
    store.append(
        task,
        AgentResponse(answer="retry", trajectory=[]),
        ScoreResult(False, 0, "ready", "retry"),
    )
    artifacts = Artifacts(Path(store.path))
    first, second = artifacts.records(latest=False)
    graph = artifacts.information_flow(first)
    assert graph["coverage"]["source"] == "workflow_evidence"
    assert any(n.get("label") == "bash" for n in graph["nodes"])
    assert "step:0:call:0" in related_nodes(graph, "step:1", direction="upstream")
    assert len(artifacts.information_flow(second)["nodes"]) == 3


def test_adapter_explicit_parallel_dataflow_and_queries():
    def adapter(row, evidence):
        return [
            {"id": "plan", "outputs": [{"id": "plan-data", "content": "plan"}]},
            {"id": "a", "inputs": ["plan-data"], "outputs": [{"id": "a-data"}]},
            {"id": "b", "inputs": ["plan-data"], "outputs": [{"id": "b-data"}]},
            {
                "id": "verify",
                "inputs": ["a-data", "b-data"],
                "outputs": [{"id": "feedback"}],
            },
            {"id": "repair:1", "inputs": ["feedback"], "depends_on": ["verify"]},
        ]

    graph = build_information_flow(record(), adapter=adapter)
    assert not graph["coverage"]["diagnostics"]
    assert {"plan", "a", "b", "verify"} <= set(related_nodes(graph, "repair:1"))
    assert "b" not in related_nodes(graph, "a", direction="downstream")


def test_sequence_is_not_dependency_and_repeated_messages_survive():
    row = record()
    row["trajectory"] = [{"role": "assistant", "content": "repeat"}] * 2
    graph = build_information_flow(row)
    assert len([n for n in graph["nodes"] if n.get("kind") == "model_response"]) == 2
    assert "step:0" not in related_nodes(graph, "step:1")


def test_projection_failure_preserves_root_and_records_diagnostic():
    graph = build_information_flow(
        record(), adapter=lambda *_: [{"id": "x", "inputs": ["missing"]}]
    )
    assert len(graph["nodes"]) == 3
    assert "Unresolved graph reference" in graph["coverage"]["diagnostics"][0]


def test_bad_observations_do_not_drop_score(tmp_path):
    store = ResultStore(str(tmp_path), "bad")
    response = AgentResponse(
        answer="1",
        trajectory=[{"role": "assistant", "content": "1", "timestamp": float("nan")}],
    )
    store.append(
        BenchmarkTask("t", "Return 1", "1"), response, ScoreResult(True, 1, "1", "1")
    )
    row = store.load()[0]
    assert row["correct"] is True
    assert row["artifact_manifest"]["workflow_evidence_error"] == "ValueError"


def test_inventory_matches_registry_and_generic_fallback_for_new_harness(tmp_path):
    from alphadiana.workflows.setup.components import AgentRegistry, load_builtin_agents

    load_builtin_agents()
    inventory = Path("docs/workflows/workflow-observability.md").read_text(encoding="utf-8")
    for name in AgentRegistry.list():
        if AgentRegistry.get(name).__module__.startswith("alphadiana.harness."):
            assert f"| `{name}` |" in inventory
        row = record()
        row["agent_name"] = name
        assert build_information_flow(row)["identity"]["agent"] == name
    assert build_information_flow(record())["identity"]["agent"] == "future_harness"


def test_clock_stops_once_before_scoring(monkeypatch):
    from alphadiana.workflows.workflow_observation import AttemptObservation

    counter = iter([10, 12])
    monkeypatch.setattr(
        "alphadiana.workflows.workflow_observation.time.monotonic", lambda: next(counter)
    )
    clock = AttemptObservation("window", "execution")
    response = AgentResponse("1", wall_time_sec=99)
    clock.finish(response)
    clock.finish(response)
    assert response.wall_time_sec == 99
    assert response.metadata["workflow_observation"]["duration_sec"] == 2


def test_rescore_keeps_original_failed_attempt_costs_and_detects_changed_source(
    tmp_path,
):
    from alphadiana.scorer.numeric import NumericScorer

    store = ResultStore(str(tmp_path), "origin")
    task = BenchmarkTask("t", "Return 1", "1")
    store.append_error(
        task,
        error={"error_type": "provider_error"},
        response=AgentResponse(None, token_usage={"completion_tokens": 4}),
    )
    store.append(
        task,
        AgentResponse("1", token_usage={"completion_tokens": 6}),
        ScoreResult(True, 1, "1", "1"),
    )
    original = Artifacts(Path(store.path))
    rescored = original.rescore(NumericScorer())
    report = WorkflowMetrics().measure([rescored])
    assert report.tables["summary"][0]["total_output_tokens"] == 10
    assert report.tables["summary"][0]["attempts"] == 2
    store.append(task, AgentResponse("1"), ScoreResult(True, 1, "1", "1"))
    report = WorkflowMetrics().measure([rescored])
    assert report.tables["summary"][0]["total_output_tokens"] is None
    assert report.coverage[rescored.path.stem]["execution_history_verified"] is False


def test_captured_zeroclaw_events_keep_time_but_do_not_invent_dependencies(tmp_path):
    from alphadiana.harness.zeroclaw.trace import normalize_trace

    path = Path(__file__).parents[2] / "fixtures/zeroclaw/native-0.6.9-tool-trace.jsonl"
    native = [json.loads(line) for line in path.read_text().splitlines()]
    trajectory, _, usage, _ = normalize_trace([], native, final_output="5017")
    row = record()
    row["trajectory"] = trajectory
    graph = build_information_flow(row)
    assert usage == {}  # Rolling-log observations cannot establish total usage.
    assert any(node.get("timestamp") for node in graph["nodes"])
    assert any(node.get("source", {}).get("native_event_id") for node in graph["nodes"])
    assert "tool_result_without_unambiguous_call_id" in graph["coverage"]["diagnostics"]




def test_registered_new_format_reaches_dashboard_without_harness_changes(
    tmp_path, monkeypatch
):
    from alphadiana.results.inspection import graph as information_flow
    from alphadiana.services.evaluation.data_loader import DataLoader

    monkeypatch.setattr(information_flow, "_TRACE_ADAPTERS", {})
    information_flow.register_trace_adapter(
        "future_harness",
        lambda row, evidence: [
            {
                "id": "native-call",
                "kind": "model_request",
                "label": "New native format",
                "inputs": ["input"],
                "outputs": [{"id": "native-answer", "content": row["predicted"]}],
                "source": {"field": "predicted", "format_version": 1},
            },
        ],
    )
    source(tmp_path, [record()])
    graph = DataLoader(str(tmp_path)).get_information_flow("run", "t")
    assert any(node["id"] == "native-call" for node in graph["nodes"])
    assert not graph["coverage"]["diagnostics"]


def test_observation_metadata_cannot_replace_graph_identity():
    row = record()
    row["metadata"]["workflow_observation"].update(
        id="input", type="data", token_usage={"completion_tokens": 999}
    )
    graph = build_information_flow(row)
    root = next(node for node in graph["nodes"] if node["id"] == "workflow")
    assert root["type"] == "behavior"
    assert root["token_usage"] == row["token_usage"]
    assert root["duration_sec"] == 2
    ids = [node["id"] for node in graph["nodes"]]
    assert len(ids) == len(set(ids))
    assert all(e["source"] in ids and e["target"] in ids for e in graph["edges"])


def test_deepseek_captured_events_reopen_with_explicit_tool_dataflow(tmp_path):
    from alphadiana.harness._native.deploy.bridge import deepseek_events

    fixture = Path(__file__).parents[2] / "fixtures/native_deepseek_events.json"
    events = json.loads(fixture.read_text(encoding="utf-8"))
    trajectory, usage = deepseek_events(events)
    task = BenchmarkTask("captured", "Read marker with shell.", "0")
    store = ResultStore(str(tmp_path), "deepseek-captured")
    store.append(
        task,
        AgentResponse("0", trajectory=trajectory, token_usage=usage),
        ScoreResult(True, 1, "0", "0"),
    )
    source = Artifacts(Path(store.path))
    graph = source.information_flow(source.records()[0])
    calls = [node for node in graph["nodes"] if node.get("kind") == "tool_call"]
    assert len(calls) == 1 and calls[0]["label"] == "bash"
    tool_result = next(
        node for node in graph["nodes"] if node.get("kind") == "tool_result"
    )
    assert calls[0]["id"] in related_nodes(graph, tool_result["id"])
    assert any("TOOL_RAN" in str(node.get("content")) for node in graph["nodes"])
    assert not graph["coverage"]["diagnostics"]
    summary = WorkflowMetrics().measure([source]).tables["summary"][0]
    assert summary["total_output_tokens"] == 8  # Streaming chunks are duplicates.
    assert summary["total_input_tokens"] == 20
    assert summary["total_cost_usd"] is None


def test_opencode_encoded_real_tool_envelopes_are_correlated_without_mutation():
    from copy import deepcopy

    fixture = (
        Path(__file__).parents[2] / "fixtures/opencode-1.3.2-encoded-tool-turn.json"
    )
    captured = json.loads(fixture.read_text(encoding="utf-8"))
    evidence = {"trajectory": captured["trajectory"]}
    original = deepcopy(evidence)
    for name in ("opencode", "terminal_bench2_opencode"):
        row = record()
        row["agent_name"] = name
        graph = build_information_flow(row, evidence)
        call = next(node for node in graph["nodes"] if node.get("kind") == "tool_call")
        result = next(
            node for node in graph["nodes"] if node.get("kind") == "tool_result"
        )
        assert call["label"] == "bash"
        assert call["id"] in related_nodes(graph, result["id"])
        assert any("Total count: 62" in str(n.get("content")) for n in graph["nodes"])
        assert not graph["coverage"]["diagnostics"]
        assert evidence == original

    # A model quoting JSON is not evidence that a tool actually executed.
    row["trajectory"] = [
        {"role": "assistant", "content": captured["trajectory"][0]["content"]}
    ]
    graph = build_information_flow(row)
    assert not any(n.get("kind") == "tool_call" for n in graph["nodes"])


def test_outcome_costs_keep_failed_usage_and_unknown_values(tmp_path):
    error = record(execution="failed", correct=False, tokens=4)
    error["error"] = {"error_type": "provider_error"}
    wrong = record("wrong", "wrong", correct=False, tokens=3)
    wrong["token_usage"].pop("prompt_tokens")
    final = record(execution="final", tokens=6)
    report = WorkflowMetrics().measure([source(tmp_path, [error, wrong, final])])
    rows = {row["outcome"]: row for row in report.tables["outcomes"]}
    assert rows["unscored"]["total_output_tokens"] == 4
    assert rows["incorrect"]["total_output_tokens"] == 3
    assert rows["incorrect"]["total_input_tokens"] is None
    assert rows["incorrect"]["missing_input_tokens"] == 1
    assert rows["correct"]["total_output_tokens"] == 6
    assert report.tables["summary"][0]["total_output_tokens"] == 13


def test_observed_parallel_timing_excludes_workflow_and_requires_clock_domain():
    events = [
        {"id": "a", "kind": "model_response", "duration_sec": 2, "started_at": 0, "clock_domain": "unix", "outputs": [{"id": "a-data"}]},
        {"id": "b", "kind": "tool_call", "duration_sec": 3, "started_at": 0, "clock_domain": "unix", "outputs": [{"id": "b-data"}]},
        {"id": "join", "kind": "model_response", "duration_sec": 1, "started_at": 3, "clock_domain": "unix", "inputs": ["a-data", "b-data"]},
    ]
    timing = build_information_flow(record(), adapter=lambda *_: events)["timing"]
    assert timing["intervals"][0]["active_sec"] == 4
    assert timing["intervals"][0]["average_parallelism"] == 1.5
    assert timing["intervals"][0]["max_concurrency"] == 2
    assert timing["observed_dependency_path_sec"] == 4
    assert timing["observed_dependency_path"] == ["b", "join"]
    assert timing["critical_path_sec"] is None
    events[1].pop("clock_domain")
    timing = build_information_flow(record(), adapter=lambda *_: events)["timing"]
    assert timing["interval_nodes"] == 2
    assert timing["timed_nodes"] == 3


def test_timing_cycle_and_missing_durations_do_not_become_complete_path():
    events = [{"id": "a", "depends_on": ["b"], "duration_sec": 2}, {"id": "b", "depends_on": ["a"]}]
    timing = build_information_flow(record(), adapter=lambda *_: events)["timing"]
    assert timing["observed_dependency_path_sec"] is None
    assert timing["path_duration_coverage_complete"] is False
    assert "dependency_cycle_prevents_path_timing" in timing["diagnostics"]
