"""Audit must produce a durable, isolated v0 -> feedback -> v1 -> reaudit chain."""

import hashlib
import json
from pathlib import Path
from typing import ClassVar

import pytest

from alphadiana.audit.config import AuditConfig
from alphadiana.audit.evidence import ExecutionEvidence, RegressionEvidence
from alphadiana.audit.kvstore import CompileRun, RegressionRun
from alphadiana.audit.kvstore import TestRun as Run
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import AgentRegistry
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from tests.unit.audit.test_verification import task

CONFIG = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture",
    "api_base": "http://example.invalid/v1",
    "timeout": 60,
}


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Verifier:
    provenance: ClassVar[dict] = {
        "image": "sha256:" + "a" * 64,
        "upstream_revision": "b" * 40,
    }
    upstream_files: ClassVar[dict] = {
        "skydiscover/synthesize/workflow/agents/2-synthesis-loop/auditor.md": "upstream role"
    }

    def __init__(self):
        self.compiled = []

    def check_environment(self, task):
        return {}

    def run(
        self, t, candidate, probe, *, timeout_sec, prefix, reference=False, test=None
    ):
        status = "passed" if reference or candidate == "repaired" else "test_failed"
        if probe == "bad probe":
            status = "execution_failed"
        source = "reference" if reference else candidate
        log = prefix + "/execution.json"
        return Run(
            ExecutionEvidence(
                digest(source), "c" * 64, status, 0 if status == "passed" else 1, log
            ),
            {
                log: json.dumps(
                    {
                        "argv": ["trusted", "test"],
                        "stderr": "actual assertion failure",
                        "exit_code": 0 if status == "passed" else 1,
                    }
                )
            },
        )

    def compile_probe(self, t, probe, *, timeout_sec, prefix):
        self.compiled.append(probe)
        ok = "does not compile" not in probe
        log = prefix + "/compile.json"
        return CompileRun(
            ok, "" if ok else "error: x was not declared", log, {log: "{}"}
        )

    def compile_candidate(self, t, candidate, *, timeout_sec, prefix):
        self.compiled.append(candidate)
        ok = "does not compile" not in candidate
        log = prefix + "/compile.json"
        return CompileRun(ok, "" if ok else "error: unordered_set", log, {log: "{}"})

    def regression(self, t, candidate, probe, mutant, *, timeout_sec, prefix):
        ref = self.run(
            t,
            candidate,
            probe,
            timeout_sec=timeout_sec,
            prefix=prefix + "/ref",
            reference=True,
        )
        cand = self.run(
            t, candidate, probe, timeout_sec=timeout_sec, prefix=prefix + "/cand"
        )
        mut = self.run(
            t, mutant, probe, timeout_sec=timeout_sec, prefix=prefix + "/mut"
        )
        return RegressionRun(
            RegressionEvidence(
                "c" * 64,
                ref.evidence,
                cand.evidence,
                (mut.evidence,),
                0,
                prefix + "/validator.json",
            ),
            {
                **ref.logs,
                **cand.logs,
                **mut.logs,
                prefix + "/validator.json": '{"exit_code":0}',
            },
        )


def response(files):
    return AgentResponse(
        "done",
        workspace_file_contents=files,
        finish_reason="stop",
        response_json={"model_call_budget": {"started_calls": 1, "exhausted": False}},
        token_usage={"prompt_tokens": 10, "completion_tokens": 5},
    )


def install_agent(monkeypatch, outputs):
    instances = []
    inputs = []

    class FakeAgent(Agent):
        def __init__(self):
            self.closed = False
            instances.append(self)

        def setup(self, cfg):
            self.config = cfg

        def solve(self, t, sandbox=None):
            inputs.append(t)
            item = outputs.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        def teardown(self):
            self.closed = True

    monkeypatch.setitem(AgentRegistry._registry, "pi", FakeAgent)
    return instances, inputs


def execute(tmp_path, config, outputs, monkeypatch, focus=None, solver_config=None):
    from alphadiana.audit.stage import AuditStage

    instances, inputs = install_agent(monkeypatch, outputs)
    store = ResultStore(str(tmp_path), "run")
    scores = []

    def score(r, *, deadline):
        scores.append(r.workspace_file_contents["candidate.cc"])
        return ScoreResult(True, 1.0, "initial", "passed")

    stage = AuditStage(
        config,
        verifier=Verifier(),
        solver_name="pi",
        solver_config=solver_config or CONFIG,
    )
    initial = response({"candidate.cc": "defective"})
    audited = task()
    if focus is not None:
        audited.metadata["audit_focus"] = focus
    result = stage.run(
        audited,
        initial,
        ScoreResult(True, 1.0, "initial", "passed"),
        evaluate=score,
        store=store,
        sample_index=0,
    )
    return result, store, instances, inputs, scores


def finding():
    return json.dumps(
        {
            "requirement": "Delete removes key",
            "expected": "absent",
            "scope": "sequential API",
            "status": "suspected_violation",
        }
    )


@pytest.mark.parametrize("tool_capped", [False, True])
def test_repair_rescores_new_digest_and_runs_fresh_audit(
    tmp_path, monkeypatch, tool_capped
):
    outputs = [
        response({"probe.cc": "probe", "finding.json": finding()}),
        response({"mutant.cc": "independent mutant"}),
        response({"candidate.cc": "repaired"}),
        response(
            {
                "probe.cc": "new probe",
                "finding.json": json.dumps(
                    {
                        "requirement": "API",
                        "expected": "correct",
                        "scope": "sequential API",
                        "status": "no_finding",
                    }
                ),
            }
        ),
    ]
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        max_model_calls=8,
        calls_per_session=2,
        probe_sessions=1,
    )
    solver_config = {
        **CONFIG,
        **({"max_turns": 3, "max_tool_calls": 1} if tool_capped else {}),
    }
    original_config = dict(solver_config)
    (final, score), store, instances, inputs, scores = execute(
        tmp_path, cfg, outputs, monkeypatch, solver_config=solver_config
    )
    assert solver_config == original_config
    if tool_capped:
        from alphadiana.harness._native.configuration import validate_config

        validate_config(instances[2].config)
        assert instances[2].config["max_turns"] == 3
        assert instances[2].config["max_tool_calls"] == 1
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and audit["finished"]
    assert [v["candidate_digest"] for v in audit["versions"]] == [
        digest("defective"),
        digest("repaired"),
    ]
    assert (
        audit["versions"][1]["parent_candidate_id"]
        == audit["versions"][0]["candidate_id"]
    )
    assert audit["versions"][0]["decision"]["outcome"] == "confirmed_violation"
    assert scores == ["repaired"] and score.score == 1.0
    assert len(instances) == 4 and all(i.closed for i in instances)
    assert all(t.problem.startswith("Inputs are under attachments/.") for t in inputs)
    assert all("at most 2 provider requests" in t.problem for t in inputs)
    assert "return exit code 1" in inputs[0].problem
    assert all(
        t.ground_truth is None and "kvstore_inputs" not in t.metadata for t in inputs
    )
    assert all(
        "evaluator/reference_kvstore.cc" not in t.attachments
        and b"reference" not in t.attachments.values()
        for t in inputs
    )
    assert b"actual assertion failure" in b"\n".join(inputs[2].attachments.values())
    records = [json.loads(line) for line in Path(store.path).read_text().splitlines()]
    assert len(records) >= 2
    assert records[-1]["metadata"]["audit"]["versions"][0][
        "candidate_digest"
    ] == digest("defective")
    assert store.load()[0]["metadata"]["candidate_digest"] == digest("repaired")
    assert any("candidate.cc" in k for k in final.workspace_file_contents)


def test_budget_exhaustion_keeps_probe_and_never_repairs_without_confirmation(
    tmp_path, monkeypatch
):
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, max_model_calls=1, calls_per_session=1
    )
    (final, _), _, instances, _, scores = execute(
        tmp_path,
        cfg,
        [response({"probe.cc": "bad probe", "finding.json": finding()})],
        monkeypatch,
    )
    assert final.metadata["audit"]["outcome"] == "inconclusive"
    assert final.metadata["audit"]["reason"] == "budget_exhausted"
    assert len(instances) == 1 and not scores
    assert "bad probe" in final.workspace_file_contents.values()


def test_environment_failure_cannot_become_no_finding(tmp_path, monkeypatch):
    cfg = AuditConfig(enabled=True, agent_config=CONFIG)
    (final, _), _, instances, _, _ = execute(
        tmp_path, cfg, [RuntimeError("environment unavailable")], monkeypatch
    )
    assert final.metadata["audit"]["outcome"] == "invalid_run"
    assert all(i.closed for i in instances)
    assert final.workspace_file_contents["candidate.cc"] == "defective"


def test_reference_failure_is_feedback_not_confirmed_violation(tmp_path, monkeypatch):
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        max_probe_repairs=1,
        max_model_calls=2,
        calls_per_session=1,
    )
    (final, _), _, _, inputs, scores = execute(
        tmp_path,
        cfg,
        [
            response({"probe.cc": "bad probe", "finding.json": finding()}),
            response({"probe.cc": "bad probe", "finding.json": finding()}),
        ],
        monkeypatch,
    )
    assert final.metadata["audit"]["outcome"] != "confirmed_violation"
    assert len(inputs) == 2 and not scores
    assert "feedback.json" in inputs[1].attachments


def test_later_passing_probe_cannot_erase_unresolved_violation(tmp_path, monkeypatch):
    from dataclasses import replace

    old = Verifier.regression

    def rejected(*args, **kwargs):
        result = old(*args, **kwargs)
        return RegressionRun(
            replace(result.evidence, validator_exit_code=2), result.logs
        )

    monkeypatch.setattr(Verifier, "regression", rejected)
    outputs = [
        response({"probe.cc": "probe", "finding.json": finding()}),
        response({"mutant.cc": "mutant"}),
        response(
            {
                "probe.cc": "passing probe",
                "finding.json": json.dumps(
                    {
                        "requirement": "API",
                        "expected": "correct",
                        "scope": "API",
                        "status": "no_finding",
                    }
                ),
            }
        ),
    ]
    old_run = Verifier.run

    def run(self, t, candidate, probe, **kwargs):
        return old_run(
            self,
            t,
            "repaired" if probe == "passing probe" else candidate,
            probe,
            **kwargs,
        )

    monkeypatch.setattr(Verifier, "run", run)
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, max_probe_repairs=1, probe_sessions=1
    )
    (final, _), _, _, _, _ = execute(tmp_path, cfg, outputs, monkeypatch)
    assert final.metadata["audit"]["outcome"] == "inconclusive"
    assert final.metadata["audit"]["reason"] == "unresolved_findings"


def test_failed_repair_rescore_keeps_new_version_and_partial_receipts(
    tmp_path, monkeypatch
):
    from alphadiana.audit.kvstore import VerificationError
    from alphadiana.audit.stage import AuditStage

    install_agent(
        monkeypatch,
        [
            response({"probe.cc": "probe", "finding.json": finding()}),
            response({"mutant.cc": "mutant"}),
            response({"candidate.cc": "repaired"}),
        ],
    )
    store = ResultStore(str(tmp_path), "run")

    def score(r, **kwargs):
        r.workspace_file_contents["initial/0/execution.json"] = "first passed"
        raise VerificationError(
            "second unavailable", {"initial/1/execution.json": "second failed"}
        )

    stage = AuditStage(
        AuditConfig(enabled=True, agent_config=CONFIG),
        verifier=Verifier(),
        solver_name="pi",
        solver_config=CONFIG,
    )
    try:
        stage.run(
            task(),
            response({"candidate.cc": "defective"}),
            ScoreResult(True, 1.0, "initial", "passed"),
            evaluate=score,
            store=store,
            sample_index=0,
        )
    except RuntimeError:
        pass
    latest = store.load()[0]
    audit = latest["metadata"]["audit"]
    assert len(audit["versions"]) == 2
    assert audit["versions"][1]["original_score"] is None
    assert latest["score"] is None
    assert latest["metadata"]["candidate_digest"] == digest("repaired")
    records = list((tmp_path / "run").rglob("execution.json"))
    contents = [p.read_text() for p in records]
    assert "first passed" in contents and "second failed" in contents


def test_interrupted_session_marks_reserved_calls_as_unknown(tmp_path, monkeypatch):
    import pytest

    from alphadiana.audit.stage import AuditStage

    class InterruptedAgent(Agent):
        def setup(self, config):
            pass

        def solve(self, t, sandbox=None):
            raise KeyboardInterrupt()

        def teardown(self):
            pass

    monkeypatch.setitem(AgentRegistry._registry, "pi", InterruptedAgent)
    store = ResultStore(str(tmp_path), "interrupted")
    stage = AuditStage(
        AuditConfig(
            enabled=True, agent_config=CONFIG, max_model_calls=2, calls_per_session=2
        ),
        verifier=Verifier(),
        solver_name="pi",
        solver_config=CONFIG,
    )
    with pytest.raises(KeyboardInterrupt):
        stage.run(
            task(),
            response({"candidate.cc": "defective"}),
            ScoreResult(True, 1.0, "initial", "passed"),
            evaluate=lambda r, **kwargs: None,
            store=store,
            sample_index=0,
        )
    audit = store.load()[0]["metadata"]["audit"]
    assert audit["finished"] is False
    assert audit["usage"]["model_calls_charged"] == 2
    assert audit["usage"]["exact_call_usage_available"] is False


def passing(requirement):
    return json.dumps(
        {
            "requirement": requirement,
            "expected": "correct",
            "scope": "sequential API",
            "status": "no_finding",
        }
    )


def treat_as_repaired(monkeypatch, probes):
    # The named probes pass on the defective candidate; any other probe fails it.
    old_run = Verifier.run

    def run(self, t, candidate, probe, **kwargs):
        subject = "repaired" if probe in probes else candidate
        return old_run(self, t, subject, probe, **kwargs)

    monkeypatch.setattr(Verifier, "run", run)


def test_no_finding_needs_every_independent_probe_direction(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0", "p1", "p2"})
    outputs = [
        response({"probe.cc": f"p{i}", "finding.json": passing(f"req {i}")})
        for i in range(3)
    ]
    cfg = AuditConfig(enabled=True, agent_config=CONFIG, probe_sessions=3)
    (final, _), _, instances, inputs, scores = execute(
        tmp_path, cfg, outputs, monkeypatch
    )
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and audit["finished"]
    assert audit["budgets"]["probe_sessions"] == 3
    assert len(instances) == 3 and not scores
    assert "covered.json" not in inputs[0].attachments
    assert json.loads(inputs[2].attachments["covered.json"]) == [
        {"requirement": "req 0", "scope": "sequential API"},
        {"requirement": "req 1", "scope": "sequential API"},
    ]
    # Every direction is a fresh session, never a repair of the passing probe.
    assert all("previous_probe.cc" not in t.attachments for t in inputs)
    assert [a["direction"] for a in audit["versions"][0]["attempts"]] == [0, 1, 2]
    assert len({a["probe_digest"] for a in audit["versions"][0]["attempts"]}) == 3


def test_later_direction_can_confirm_violation_missed_by_first(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    outputs = [
        response({"probe.cc": "p0", "finding.json": passing("monotonic recovery")}),
        response({"probe.cc": "delete probe", "finding.json": finding()}),
        response({"mutant.cc": "independent mutant"}),
    ]
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=2, max_repair_rounds=0
    )
    (final, _), _, _, inputs, _ = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    assert audit["outcome"] == "confirmed_violation"
    assert b"monotonic recovery" in inputs[1].attachments["covered.json"]


def test_budget_spent_before_all_directions_pass_is_inconclusive(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=3,
        max_model_calls=1,
        calls_per_session=1,
    )
    (final, _), _, instances, _, _ = execute(
        tmp_path,
        cfg,
        [response({"probe.cc": "p0", "finding.json": passing("req 0")})],
        monkeypatch,
    )
    audit = final.metadata["audit"]
    assert (audit["outcome"], audit["reason"]) == ("inconclusive", "budget_exhausted")
    assert len(instances) == 1


def invalid_probe():
    return response({"probe.cc": "p", "finding.json": "not json"})


def test_exhausted_direction_is_reissued_instead_of_counted(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0", "p1"})
    outputs = [
        invalid_probe(),
        response({"probe.cc": "p0", "finding.json": passing("req 0")}),
        response({"probe.cc": "p1", "finding.json": passing("req 1")}),
    ]
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=2, max_probe_repairs=0
    )
    (final, _), _, instances, _, _ = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    assert (audit["outcome"], audit["reason"]) == (
        "no_finding",
        "no_violation_within_recorded_scope",
    )
    assert len(instances) == 3
    verified = [a for a in audit["versions"][0]["attempts"] if "direction" in a]
    assert [a["direction"] for a in verified] == [1, 2]


def test_reissued_directions_are_bounded(tmp_path, monkeypatch):
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=1, max_probe_repairs=0
    )
    (final, _), _, instances, _, _ = execute(
        tmp_path, cfg, [invalid_probe(), invalid_probe()], monkeypatch
    )
    audit = final.metadata["audit"]
    assert (audit["outcome"], audit["reason"]) == (
        "inconclusive",
        "probe_attempts_exhausted",
    )
    assert len(instances) == 2


def test_truncated_session_is_never_started(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=2,
        max_model_calls=2,
        calls_per_session=2,
    )
    (final, _), _, instances, _, _ = execute(
        tmp_path,
        cfg,
        [response({"probe.cc": "p0", "finding.json": passing("req 0")})],
        monkeypatch,
    )
    audit = final.metadata["audit"]
    # The fixture charges one call, so one remains: too few for a full session.
    assert audit["reason"] == "budget_exhausted"
    assert len(instances) == 1
    assert [s["allocated_calls"] for s in audit["sessions"]] == [2]


def test_probing_leaves_reserve_for_confirmed_violation(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=2,
        max_model_calls=3,
        calls_per_session=1,
        reaudit_reserve_calls=2,
    )
    (final, _), _, instances, _, _ = execute(
        tmp_path,
        cfg,
        [response({"probe.cc": "p0", "finding.json": passing("req 0")})],
        monkeypatch,
    )
    audit = final.metadata["audit"]
    assert audit["reason"] == "budget_exhausted"
    assert audit["budgets"]["reaudit_reserve_calls"] == 2
    assert len(instances) == 1


def test_reserve_funds_mutant_repair_and_fresh_audit(tmp_path, monkeypatch):
    outputs = [
        response({"probe.cc": "probe", "finding.json": finding()}),
        response({"mutant.cc": "independent mutant"}),
        response({"candidate.cc": "repaired"}),
        response({"probe.cc": "new probe", "finding.json": passing("API")}),
    ]
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=1,
        max_model_calls=4,
        calls_per_session=1,
        reaudit_reserve_calls=2,
    )
    (final, _), _, instances, _, scores = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and audit["finished"]
    assert audit["versions"][0]["decision"]["outcome"] == "confirmed_violation"
    assert len(instances) == 4 and scores == ["repaired"]


def test_compile_failure_is_fixed_without_spending_test_repairs(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    outputs = [
        response({"probe.cc": "p0 does not compile", "finding.json": passing("r")}),
        response({"probe.cc": "p0 does not compile", "finding.json": passing("r")}),
        response({"probe.cc": "p0", "finding.json": passing("r")}),
    ]
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=1,
        max_probe_repairs=0,
        max_compile_fixes=2,
    )
    (final, _), _, instances, inputs, _ = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    assert (audit["outcome"], len(instances)) == ("no_finding", 3)
    assert audit["budgets"]["max_compile_fixes"] == 2
    attempts = audit["versions"][0]["attempts"]
    assert [a.get("compile_failed", False) for a in attempts] == [True, True, False]
    # Fixes start from the failed probe and see the actual compiler output.
    feedback = json.loads(inputs[1].attachments["feedback.json"])
    assert "not declared" in feedback["compile_error"]
    assert inputs[1].attachments["previous_probe.cc"] == b"p0 does not compile"
    assert "compile_error" in inputs[1].problem
    assert all(b"probe passed" in t.attachments["probe_skeleton.cc"] for t in inputs)
    assert "results" not in attempts[0]


def test_compile_failures_beyond_the_fix_budget_spend_test_repairs(
    tmp_path, monkeypatch
):
    bad = response({"probe.cc": "does not compile", "finding.json": passing("r")})
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=1,
        max_probe_repairs=0,
        max_compile_fixes=1,
    )
    # Two directions (the reissue bound) of one free fix plus one attempt each.
    (final, _), _, instances, _, scores = execute(tmp_path, cfg, [bad] * 4, monkeypatch)
    audit = final.metadata["audit"]
    assert (audit["outcome"], audit["reason"]) == (
        "inconclusive",
        "probe_attempts_exhausted",
    )
    assert len(instances) == 4 and not scores


def test_uncompiled_probe_never_reaches_reference_or_candidate(tmp_path, monkeypatch):
    runs = []
    old = Verifier.run

    def run(self, t, candidate, probe, **kwargs):
        runs.append(probe)
        return old(self, t, candidate, probe, **kwargs)

    monkeypatch.setattr(Verifier, "run", run)
    bad = response({"probe.cc": "does not compile", "finding.json": finding()})
    cfg = AuditConfig(
        enabled=True,
        agent_config=CONFIG,
        probe_sessions=1,
        max_probe_repairs=0,
        max_compile_fixes=0,
    )
    execute(tmp_path, cfg, [bad, bad], monkeypatch)
    assert runs == []


def test_execution_decides_even_when_model_claims_a_violation(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    cfg = AuditConfig(enabled=True, agent_config=CONFIG, probe_sessions=1)
    (final, _), _, instances, _, scores = execute(
        tmp_path,
        cfg,
        [response({"probe.cc": "p0", "finding.json": finding()})],
        monkeypatch,
    )
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and len(instances) == 1 and not scores
    assert audit["versions"][0]["attempts"][0]["claim_matches_execution"] is False


def test_direction_keeps_its_first_requirement(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    outputs = [
        response({"probe.cc": "bad probe", "finding.json": finding()}),
        response({"probe.cc": "p0", "finding.json": passing("something else")}),
        response({"probe.cc": "p0", "finding.json": passing("fresh requirement")}),
    ]
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=1, max_probe_repairs=1
    )
    (final, _), _, instances, inputs, _ = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    attempts = audit["versions"][0]["attempts"]
    assert "direction.json" not in inputs[0].attachments
    assert json.loads(inputs[1].attachments["direction.json"]) == {
        "requirement": "Delete removes key"
    }
    assert "requirement_changed" in attempts[1]["artifact_error"]
    # The switched requirement covers nothing; a fresh direction is reissued.
    assert "direction.json" not in inputs[2].attachments
    assert audit["outcome"] == "no_finding" and len(instances) == 3
    assert attempts[-1]["claimed"]["requirement"] == "fresh requirement"


def test_repair_that_does_not_compile_gets_compiler_feedback(tmp_path, monkeypatch):
    outputs = [
        response({"probe.cc": "probe", "finding.json": finding()}),
        response({"mutant.cc": "independent mutant"}),
        response({"candidate.cc": "repaired does not compile"}),
        response({"candidate.cc": "repaired"}),
        response({"probe.cc": "new probe", "finding.json": passing("API")}),
    ]
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=1, max_compile_fixes=1
    )
    (final, _), _, instances, inputs, scores = execute(
        tmp_path, cfg, outputs, monkeypatch
    )
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and len(instances) == 5
    # Only the compiling repair becomes a version and is scored.
    assert scores == ["repaired"]
    assert audit["versions"][1]["candidate_digest"] == digest("repaired")
    checks = audit["versions"][0]["repair_compile_checks"]
    assert [c["compiled"] for c in checks] == [False, True]
    fix = inputs[3]
    assert fix.attachments["candidate.cc"] == b"repaired does not compile"
    assert (
        "unordered_set" in json.loads(fix.attachments["feedback.json"])["compile_error"]
    )
    assert "fix only the compiler errors" in fix.problem


def test_repair_still_not_compiling_is_kept_and_scored(tmp_path, monkeypatch):
    outputs = [
        response({"probe.cc": "probe", "finding.json": finding()}),
        response({"mutant.cc": "independent mutant"}),
        response({"candidate.cc": "repaired does not compile"}),
    ]
    cfg = AuditConfig(
        enabled=True, agent_config=CONFIG, probe_sessions=1, max_compile_fixes=0
    )
    (final, _), _, instances, _, scores = execute(tmp_path, cfg, outputs, monkeypatch)
    audit = final.metadata["audit"]
    assert len(instances) == 3 and scores == ["repaired does not compile"]
    assert audit["versions"][1]["candidate_digest"] == digest(
        "repaired does not compile"
    )
    assert (audit["outcome"], audit["reason"]) == (
        "inconclusive",
        "repair_did_not_pass_retained_regression",
    )


def test_contract_areas_assign_each_direction(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0", "p1"})
    outputs = [
        response({"probe.cc": "p0", "finding.json": passing("durable deletes")}),
        response({"probe.cc": "p1", "finding.json": passing("atomic RMW")}),
    ]
    # probe_sessions applies only without areas; every area needs a direction.
    cfg = AuditConfig(enabled=True, agent_config=CONFIG, probe_sessions=5)
    areas = ["api.operations[3]: Delete", "concurrency: thread-safe"]
    (final, _), _, instances, inputs, _ = execute(
        tmp_path, cfg, outputs, monkeypatch, focus=areas
    )
    audit = final.metadata["audit"]
    assert audit["outcome"] == "no_finding" and len(instances) == 2
    assert audit["focus_areas"] == areas
    assert [json.loads(t.attachments["direction.json"]) for t in inputs] == [
        {"focus": area} for area in areas
    ]
    assert [a["focus"] for a in audit["versions"][0]["attempts"]] == areas
    assert all("audit_notes.md" not in t.attachments for t in inputs)
    assert "512 MB /tmp" in inputs[0].problem


def test_exhausted_area_gets_one_fresh_direction(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    outputs = [
        invalid_probe(),
        response({"probe.cc": "p0", "finding.json": passing("durable deletes")}),
    ]
    cfg = AuditConfig(enabled=True, agent_config=CONFIG, max_probe_repairs=0)
    (final, _), _, instances, inputs, _ = execute(
        tmp_path, cfg, outputs, monkeypatch, focus=["concurrency: x"]
    )
    assert final.metadata["audit"]["outcome"] == "no_finding" and len(instances) == 2
    assert json.loads(inputs[1].attachments["direction.json"]) == {
        "focus": "concurrency: x"
    }
    assert "feedback.json" not in inputs[1].attachments


def test_feedback_diagnoses_a_probe_the_reference_cannot_run(tmp_path, monkeypatch):
    treat_as_repaired(monkeypatch, {"p0"})
    outputs = [
        response({"probe.cc": "bad probe", "finding.json": finding()}),
        response({"probe.cc": "p0", "finding.json": finding()}),
    ]
    cfg = AuditConfig(enabled=True, agent_config=CONFIG, max_probe_repairs=1)
    (final, _), _, _, inputs, _ = execute(
        tmp_path, cfg, outputs, monkeypatch, focus=["api.operations[3]: Delete"]
    )
    feedback = json.loads(inputs[1].attachments["feedback.json"])
    assert "trusted reference" in feedback["diagnosis"]
    assert json.loads(inputs[1].attachments["direction.json"]) == {
        "focus": "api.operations[3]: Delete",
        "requirement": "Delete removes key",
    }
    assert final.metadata["audit"]["outcome"] == "no_finding"
