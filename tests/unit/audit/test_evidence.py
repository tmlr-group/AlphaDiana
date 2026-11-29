"""Evaluator receipts, rather than model assertions, authorize audit outcomes."""

from dataclasses import replace

import pytest

from alphadiana.audit.evidence import (
    AuditAttempt,
    ExecutionEvidence,
    FindingEvidence,
    RegressionEvidence,
    assess_finding,
    finish_audit,
)

CANDIDATE = "a" * 64
REFERENCE = "b" * 64
MUTANT = "c" * 64
TEST = "d" * 64
PROBE = "e" * 64


def execution(subject, test=TEST, status="passed", exit_code=0, ref="runs/check.json"):
    return ExecutionEvidence(subject, test, status, exit_code, ref)


def finding():
    return FindingEvidence(
        candidate_digest=CANDIDATE,
        reference_digest=REFERENCE,
        requirement_id="kv.delete",
        expected="A deleted key is absent after reopening the store.",
        observed="The deleted key is returned after reopening the store.",
        reproduction=("bash", "test.sh", "delete_reopen.cc"),
        probe=execution(CANDIDATE, PROBE, "test_failed", 1, "probe.json"),
        regression=RegressionEvidence(
            test_digest=TEST,
            reference=execution(REFERENCE),
            candidate=execution(CANDIDATE, status="test_failed", exit_code=1),
            mutants=(execution(MUTANT, status="test_failed", exit_code=1),),
            validator_exit_code=0,
            validator_log_ref="validate.json",
        ),
    )


def test_confirmation_requires_actual_candidate_probe():
    evidence = finding()
    assert assess_finding(evidence).outcome == "confirmed_violation"
    verdict = assess_finding(replace(evidence, probe=None))
    assert verdict.outcome == "inconclusive"
    assert verdict.reason == "missing_candidate_probe"


@pytest.mark.parametrize(
    "status,code",
    [
        ("timeout", 124),
        ("execution_failed", 1),
        ("not_run", None),
        ("passed", 0),
    ],
)
def test_execution_failure_or_passing_probe_is_not_a_violation(status, code):
    evidence = finding()
    verdict = assess_finding(
        replace(evidence, probe=execution(CANDIDATE, PROBE, status, code))
    )
    assert verdict.outcome != "confirmed_violation"


@pytest.mark.parametrize("subject", ["reference", "candidate"])
def test_all_regression_subjects_must_have_the_expected_verdict(subject):
    evidence = finding()
    bad = execution(
        REFERENCE if subject == "reference" else CANDIDATE,
        status="test_failed" if subject == "reference" else "passed",
        exit_code=1 if subject == "reference" else 0,
    )
    verdict = assess_finding(
        replace(evidence, regression=replace(evidence.regression, **{subject: bad}))
    )
    assert verdict.outcome != "confirmed_violation"


@pytest.mark.parametrize(
    "status,code", [("passed", 0), ("timeout", 124), ("execution_failed", 1)]
)
def test_mutant_timeout_or_build_failure_is_not_a_caught_mutant(status, code):
    evidence = finding()
    regression = replace(
        evidence.regression, mutants=(execution(MUTANT, status=status, exit_code=code),)
    )
    assert (
        assess_finding(replace(evidence, regression=regression)).outcome
        != "confirmed_violation"
    )


@pytest.mark.parametrize("code", [1, 2, 124, None])
def test_upstream_rejection_or_missing_verdict_cannot_validate_regression(code):
    evidence = finding()
    regression = replace(evidence.regression, validator_exit_code=code)
    assert (
        assess_finding(replace(evidence, regression=regression)).outcome
        != "confirmed_violation"
    )


def test_probe_from_an_old_candidate_is_invalid():
    evidence = finding()
    probe = replace(evidence.probe, subject_digest="f" * 64)
    verdict = assess_finding(replace(evidence, probe=probe))
    assert (verdict.outcome, verdict.reason) == (
        "invalid_run",
        "candidate_digest_mismatch",
    )


@pytest.mark.parametrize("subject", ["reference", "candidate"])
def test_regression_cannot_substitute_a_different_subject(subject):
    evidence = finding()
    regression = replace(
        evidence.regression,
        **{subject: execution("f" * 64, status="test_failed", exit_code=1)},
    )
    assert (
        assess_finding(replace(evidence, regression=regression)).outcome
        == "invalid_run"
    )


def test_regression_cannot_compare_results_from_different_test_bytes():
    evidence = finding()
    regression = replace(
        evidence.regression, mutants=(execution(MUTANT, "f" * 64, "test_failed", 1),)
    )
    verdict = assess_finding(replace(evidence, regression=regression))
    assert (verdict.outcome, verdict.reason) == ("invalid_run", "test_digest_mismatch")


@pytest.mark.parametrize(
    "field,value",
    [
        ("requirement_id", ""),
        ("expected", ""),
        ("observed", ""),
        ("reproduction", ()),
    ],
)
def test_confirmation_requires_contract_and_reproduction_evidence(field, value):
    assert (
        assess_finding(replace(finding(), **{field: value})).outcome
        != "confirmed_violation"
    )


@pytest.mark.parametrize(
    "status,code", [("passed", 1), ("test_failed", 0), ("test_failed", None)]
)
def test_contradictory_execution_receipt_is_rejected(status, code):
    with pytest.raises(ValueError):
        execution(CANDIDATE, status=status, exit_code=code)


def test_receipt_requires_content_identity_and_persisted_log():
    with pytest.raises(ValueError):
        execution("candidate-name")
    with pytest.raises(ValueError):
        execution(CANDIDATE, ref="")


def test_no_finding_requires_a_completed_recorded_scope():
    attempt = AuditAttempt("kv.delete", "probe.json", None)
    assert finish_audit((attempt,), scope_complete=True).outcome == "no_finding"
    assert finish_audit((attempt,), scope_complete=False).outcome == "inconclusive"
    assert finish_audit((), scope_complete=True).outcome == "inconclusive"


def test_budget_exhaustion_is_distinct_from_environment_failure():
    attempt = AuditAttempt("kv.delete", "probe.json", None)
    budget = finish_audit((attempt,), scope_complete=False, budget_exhausted=True)
    failed = finish_audit(
        (attempt,), scope_complete=False, execution_error="compiler_missing"
    )
    assert (budget.outcome, budget.reason) == ("inconclusive", "budget_exhausted")
    assert (failed.outcome, failed.reason) == ("invalid_run", "compiler_missing")


def test_partial_audit_retains_a_previously_confirmed_finding():
    attempt = AuditAttempt("kv.delete", "probe.json", finding())
    verdict = finish_audit((attempt,), scope_complete=False, budget_exhausted=True)
    assert verdict.outcome == "confirmed_violation"
    assert verdict.scope_complete is False
    assert verdict.budget_exhausted is True
    assert verdict.finding_indices == (0,)


def test_suspected_finding_never_becomes_no_finding_by_default():
    attempt = AuditAttempt(
        "kv.delete", "probe.json", replace(finding(), regression=None)
    )
    assert finish_audit((attempt,), scope_complete=True).outcome == "inconclusive"
