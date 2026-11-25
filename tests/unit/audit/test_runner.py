"""The existing Runner, not a standalone demo, owns audit invocation."""

import json

import pytest

from alphadiana.audit.config import AuditConfig
from alphadiana.scorer.base import ScoreResult
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.workflows.setup.components import register_builtin_components
from tests.unit.audit.test_stage import CONFIG, Verifier, install_agent, response
from tests.unit.audit.test_task import fixture_tree


def config(tmp_path, enabled):
    return ExperimentConfig(
        "pi",
        "v1",
        "skysynth_kvstore",
        "skysynth_kvstore",
        run_id="audit-run",
        output_dir=str(tmp_path / "results"),
        task_retries=0,
        agent_config={**CONFIG, "output_files": ["candidate.cc"]},
        benchmark_config={
            "tasks": [
                {
                    "id": "store",
                    "root": str(fixture_tree(tmp_path)),
                    "initial_tests": ["initial.cc"],
                }
            ]
        },
        audit=AuditConfig(enabled=enabled, agent_config=CONFIG, probe_sessions=1),
    )


@pytest.mark.parametrize("enabled", [False, True])
def test_runner_dispatches_only_when_opted_in(tmp_path, monkeypatch, enabled):
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer

    register_builtin_components()
    outputs = [response({"candidate.cc": "repaired"})]
    if enabled:
        outputs.append(
            response(
                {
                    "probe.cc": "probe",
                    "finding.json": json.dumps(
                        {
                            "requirement": "API",
                            "expected": "correct",
                            "scope": "API",
                            "status": "no_finding",
                        }
                    ),
                }
            )
        )
    instances, inputs = install_agent(monkeypatch, outputs)
    preflight_tasks = []
    monkeypatch.setattr(
        Verifier,
        "check_environment",
        lambda self, task: preflight_tasks.append(task.task_id) or {},
    )

    def setup(self, cfg):
        self.verifier = Verifier()

    monkeypatch.setattr(KvstoreScorer, "setup", setup)
    monkeypatch.setattr(
        KvstoreScorer, "score", lambda self, t, r: ScoreResult(True, 1, "pass", "pass")
    )
    cfg = config(tmp_path, enabled)
    runner = Runner(cfg)
    try:
        runner.setup()
        runner.run()
        record = runner.result_store.load()[0]
    finally:
        runner.teardown()
    assert record["score"] == 1
    assert preflight_tasks == ["store"]
    assert "kvstore_inputs" not in inputs[0].metadata
    assert "kvstore_initial_tests" not in inputs[0].metadata
    assert "evaluator/reference_kvstore.cc" not in inputs[0].attachments
    if enabled:
        assert record["metadata"]["audit"]["outcome"] == "no_finding"
        assert len(instances) == 2
        assert inputs[0] is not inputs[1]
    else:
        assert "audit" not in record["metadata"] and len(instances) == 1


def test_incomplete_audit_fails_strict_report_but_keeps_original_score(
    tmp_path, monkeypatch
):
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer

    register_builtin_components()
    invalid = response({"probe.cc": "probe", "finding.json": "not json"})
    # Two directions (the reissue bound for probe_sessions=1) of three attempts.
    install_agent(monkeypatch, [response({"candidate.cc": "repaired"})] + [invalid] * 6)
    monkeypatch.setattr(
        KvstoreScorer, "setup", lambda self, cfg: setattr(self, "verifier", Verifier())
    )
    monkeypatch.setattr(
        KvstoreScorer, "score", lambda self, t, r: ScoreResult(True, 1, "pass", "pass")
    )
    runner = Runner(config(tmp_path, True))
    try:
        runner.setup()
        summary = runner.run()
        record = runner.result_store.load()[0]
    finally:
        runner.teardown()
    assert record["score"] == 1
    assert record["metadata"]["audit"]["outcome"] == "inconclusive"
    assert summary.strict_report_failed
    assert any(
        issue.startswith("audit_incomplete=") for issue in summary.strict_report_issues
    )


def test_unsupported_audit_is_rejected_before_agent_start(tmp_path, monkeypatch):
    register_builtin_components()
    instances, _ = install_agent(monkeypatch, [])
    cfg = config(tmp_path, True)
    cfg.scorer_name = "numeric"
    with pytest.raises(ValueError):
        Runner(cfg).setup()
    assert instances == []


def test_kv_solver_requires_candidate_export_before_agent_start(tmp_path, monkeypatch):
    register_builtin_components()
    instances, _ = install_agent(monkeypatch, [])
    cfg = config(tmp_path, True)
    cfg.agent_config.pop("output_files")
    with pytest.raises(ValueError, match="output_files"):
        Runner(cfg).setup()
    assert instances == []


def test_samples_keep_separate_artifacts_and_pending_audit_is_not_skipped(
    tmp_path, monkeypatch
):
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer
    from alphadiana.harness.base import Agent
    from alphadiana.harness.registry import AgentRegistry

    register_builtin_components()
    calls = []

    class Fixed(Agent):
        def setup(self, cfg):
            self.cfg = cfg

        def solve(self, t, sandbox=None):
            calls.append(t.task_id)
            if self.cfg["output_files"] == ["candidate.cc"]:
                return response({"candidate.cc": "repaired"})
            return response(
                {
                    "probe.cc": "probe",
                    "finding.json": json.dumps(
                        {
                            "requirement": "API",
                            "expected": "correct",
                            "scope": "API",
                            "status": "no_finding",
                        }
                    ),
                }
            )

    monkeypatch.setitem(AgentRegistry._registry, "pi", Fixed)
    monkeypatch.setattr(
        KvstoreScorer, "setup", lambda self, cfg: setattr(self, "verifier", Verifier())
    )
    monkeypatch.setattr(
        KvstoreScorer, "score", lambda self, t, r: ScoreResult(True, 1, "pass", "pass")
    )
    cfg = config(tmp_path, True)
    cfg.num_samples = 2
    cfg.max_concurrent = 2
    runner = Runner(cfg)
    try:
        runner.setup()
        runner.run()
        records = runner.result_store.load()
        assert len(records) == 2 and len(calls) == 4
        assert (
            records[0]["metadata"]["audit"]["audit_id"]
            != records[1]["metadata"]["audit"]["audit_id"]
        )
        paths = [
            set(r["artifact_manifest"]["files"]["workspace_files"].values())
            for r in records
        ]
        assert paths[0].isdisjoint(paths[1])
        t = runner.benchmark.load_tasks(cfg.benchmark_config)[0]
        pending = response({"candidate.cc": "repaired"})
        pending.metadata["audit"] = {"finished": False, "outcome": "inconclusive"}
        runner.result_store.append(
            t, pending, ScoreResult(True, 1, "pass", "pass"), sample_index=0
        )
    finally:
        runner.teardown()
    second = Runner(cfg)
    try:
        second.setup()
        second.run()
        assert len(calls) == 6
        assert all(
            r["metadata"]["audit"]["finished"] for r in second.result_store.load()
        )
    finally:
        second.teardown()


def test_disabled_audit_resumes_without_reading_audit_metadata(tmp_path, monkeypatch):
    from alphadiana.benchmarks.skysynth_kvstore.scorer import KvstoreScorer
    from alphadiana.results.store import ResultStore

    register_builtin_components()
    _instances, inputs = install_agent(
        monkeypatch, [response({"candidate.cc": "correct"})]
    )
    monkeypatch.setattr(
        KvstoreScorer, "setup", lambda self, cfg: setattr(self, "verifier", Verifier())
    )
    monkeypatch.setattr(
        KvstoreScorer, "score", lambda self, t, r: ScoreResult(True, 1, "pass", "pass")
    )
    cfg = config(tmp_path, False)
    for iteration in range(2):
        runner = Runner(cfg)
        try:
            runner.setup()
            if iteration:
                original_load = ResultStore.load

                def legacy_load(store, original_load=original_load):
                    rows = original_load(store)
                    for row in rows:
                        row.setdefault("metadata", {})["audit"] = None
                    return rows

                monkeypatch.setattr(ResultStore, "load", legacy_load)
            summary = runner.run()
            assert not summary.strict_report_failed
        finally:
            runner.teardown()
    assert (
        len(inputs) == 1
    )  # Setup may construct an agent; resume must not solve again.
