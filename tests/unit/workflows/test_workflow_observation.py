"""Exercise shared Runner clocks with a new harness and no harness instrumentation."""

import pytest

import alphadiana as ad
from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.setup.components import (
    AgentRegistry,
    BenchmarkRegistry,
    ScorerRegistry,
)
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.scorer.numeric import NumericScorer


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("concurrent", [1, 2])
def test_new_harness_retry_and_resumption(tmp_path, monkeypatch, enabled, concurrent):
    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask(str(i), "Return 1", "1") for i in range(2)]

    class NewHarness(Agent):
        def setup(self, config):
            self.first = True

        def execution_identity(self):
            return {"fixture_version": "workflow-1"}

        def solve(self, task, sandbox=None):
            response = AgentResponse(
                "1",
                token_usage={"prompt_tokens": 3, "completion_tokens": 2},
                wall_time_sec=99,
            )
            if task.task_id == "0" and self.first:
                self.first = False
                error = RuntimeError("constructed transient failure")
                error.partial_response = response
                raise error
            return response

    for registry, name, implementation in [
        (BenchmarkRegistry, "workflow_data", Data),
        (AgentRegistry, "workflow_new", NewHarness),
        (ScorerRegistry, "workflow_score", NumericScorer),
    ]:
        monkeypatch.setitem(registry._registry, name, implementation)
    runner = ad.runner(
        output_dir=str(tmp_path),
        run_id="observed",
        max_concurrent=concurrent,
        task_retries=1,
        task_retry_on_recoverable_only=False,
        metadata={"observe_workflow": enabled},
    )
    options = {
        "agent": ad.agent("workflow_new", version="fixture-1"),
        "data": ad.dataset("workflow_data"),
        "scorer": ad.scorer.create("workflow_score"),
    }
    artifacts = runner.compute(**options)
    assert artifacts.store.load_manifest()["agent_identity"] == {"fixture_version": "workflow-1"}
    records = artifacts.records(latest=False)
    assert len(records) == 3
    assert all(r["wall_time_sec"] == 99 for r in records)
    assert all(("workflow_observation" in r["metadata"]) == enabled for r in records)
    assert all(
        ("workflow_evidence" in r["artifact_manifest"]["files"]) == enabled
        for r in records
    )
    report = WorkflowMetrics().measure([artifacts])
    summary = report.tables["summary"][0]
    assert summary["attempts"] == 3 and summary["correct"] == 2
    assert summary["total_output_tokens"] == 6
    assert (summary["correct_per_sec"] is not None) == enabled
    if enabled:
        assert report.tables["samples"][0]["elapsed_sec"] >= 0
    resumed = runner.compute(**options)
    assert len(resumed.records(latest=False)) == 3
    if enabled:
        windows = WorkflowMetrics().measure([resumed]).tables["windows"]
        assert len(windows) == 2
        assert windows[-1]["cohort"] == []
        assert windows[-1]["correct_per_sec"] is None
