"""Decide audit outcomes from evaluator-owned execution receipts.

These types are not a model-output schema. Only the trusted verification adapter
may classify a completed run as ``test_failed``; a compiler/runtime failure is
``execution_failed``. The requirement/expected/observed text remains a recorded
contract interpretation, not a machine-checked proof of that interpretation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Digest = str
ExecutionStatus = Literal[
    "passed", "test_failed", "execution_failed", "timeout", "not_run"
]
AuditOutcome = Literal[
    "confirmed_violation", "no_finding", "inconclusive", "invalid_run"
]


def _digest(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Evidence requires a lowercase SHA-256 content digest")


@dataclass(frozen=True)
class ExecutionEvidence:
    subject_digest: Digest
    test_digest: Digest
    status: ExecutionStatus
    exit_code: int | None
    log_ref: str

    def __post_init__(self) -> None:
        _digest(self.subject_digest)
        _digest(self.test_digest)
        if not isinstance(self.log_ref, str) or not self.log_ref.strip():
            raise ValueError("Execution evidence requires a persisted log reference")
        if self.status not in {
            "passed",
            "test_failed",
            "execution_failed",
            "timeout",
            "not_run",
        }:
            raise ValueError("Unknown execution evidence status")
        if self.exit_code is not None and type(self.exit_code) is not int:
            raise ValueError("exit_code must be an integer or None")
        if self.status == "passed" and self.exit_code != 0:
            raise ValueError("A passing execution must exit 0")
        if self.status == "test_failed" and (
            self.exit_code is None or self.exit_code <= 0
        ):
            raise ValueError("A test failure requires a completed nonzero test verdict")
        if self.status in {"timeout", "not_run"} and self.exit_code == 0:
            raise ValueError(
                "A failed or absent execution cannot have a successful exit"
            )


@dataclass(frozen=True)
class RegressionEvidence:
    test_digest: Digest
    reference: ExecutionEvidence
    candidate: ExecutionEvidence
    mutants: tuple[ExecutionEvidence, ...]
    validator_exit_code: int | None
    validator_log_ref: str

    def __post_init__(self) -> None:
        _digest(self.test_digest)
        if (
            self.validator_exit_code is not None
            and type(self.validator_exit_code) is not int
        ):
            raise ValueError("Validator exit code must be an integer or None")


@dataclass(frozen=True)
class FindingEvidence:
    candidate_digest: Digest
    reference_digest: Digest
    requirement_id: str
    expected: str
    observed: str
    reproduction: tuple[str, ...]
    probe: ExecutionEvidence | None
    regression: RegressionEvidence | None

    def __post_init__(self) -> None:
        _digest(self.candidate_digest)
        _digest(self.reference_digest)


@dataclass(frozen=True)
class AuditAttempt:
    requirement_id: str
    probe_log_ref: str
    finding: FindingEvidence | None

    def __post_init__(self) -> None:
        if not self.requirement_id.strip() or not self.probe_log_ref.strip():
            raise ValueError("An audit attempt needs a requirement and probe log")


@dataclass(frozen=True)
class AuditDecision:
    outcome: AuditOutcome
    reason: str
    finding_indices: tuple[int, ...] = ()
    scope_complete: bool = False
    budget_exhausted: bool = False


def assess_finding(evidence: FindingEvidence) -> AuditDecision:
    """Require an actual violation and an independently validated regression.

    Digest mismatches invalidate the run. Missing/insufficient evidence never
    becomes ``no_finding``. Upstream validation success alone is insufficient:
    the same regression must reject the actual candidate as well as a mutant.
    """
    if (
        not all(
            isinstance(value, str) and value.strip()
            for value in (
                evidence.requirement_id,
                evidence.expected,
                evidence.observed,
            )
        )
        or not evidence.reproduction
        or not all(isinstance(arg, str) and arg for arg in evidence.reproduction)
    ):
        return AuditDecision("inconclusive", "missing_contract_or_reproduction")
    probe = evidence.probe
    if probe is None:
        return AuditDecision("inconclusive", "missing_candidate_probe")
    if probe.subject_digest != evidence.candidate_digest:
        return AuditDecision("invalid_run", "candidate_digest_mismatch")
    if probe.status in {"execution_failed", "not_run"}:
        return AuditDecision("invalid_run", "probe_execution_failed")
    if probe.status != "test_failed":
        return AuditDecision("inconclusive", "probe_did_not_confirm_violation")
    regression = evidence.regression
    if regression is None:
        return AuditDecision("inconclusive", "missing_regression_validation")
    if regression.reference.subject_digest != evidence.reference_digest:
        return AuditDecision("invalid_run", "reference_digest_mismatch")
    if regression.candidate.subject_digest != evidence.candidate_digest:
        return AuditDecision("invalid_run", "candidate_digest_mismatch")
    runs = (regression.reference, regression.candidate, *regression.mutants)
    if any(run.test_digest != regression.test_digest for run in runs):
        return AuditDecision("invalid_run", "test_digest_mismatch")
    if any(run.status in {"execution_failed", "not_run"} for run in runs):
        return AuditDecision("invalid_run", "regression_execution_failed")
    if any(run.status == "timeout" for run in runs):
        return AuditDecision("inconclusive", "regression_timeout")
    if not regression.validator_log_ref.strip() or regression.validator_exit_code != 0:
        return AuditDecision("inconclusive", "upstream_validation_not_accepted")
    if regression.reference.status != "passed":
        return AuditDecision("inconclusive", "reference_rejected_regression")
    if regression.candidate.status != "test_failed":
        return AuditDecision("inconclusive", "regression_did_not_reject_candidate")
    if not regression.mutants or not any(
        run.status == "test_failed" for run in regression.mutants
    ):
        return AuditDecision("inconclusive", "no_mutant_rejected")
    return AuditDecision(
        "confirmed_violation", "candidate_violation_and_validated_regression"
    )


def finish_audit(
    attempts: tuple[AuditAttempt, ...],
    *,
    scope_complete: bool,
    budget_exhausted: bool = False,
    execution_error: str | None = None,
) -> AuditDecision:
    """Summarize the recorded scope without erasing confirmed findings.

    A round-level infrastructure failure invalidates the round, while its
    confirmed finding indices remain visible for diagnosis. A spent budget
    does not erase a finding already established by complete evidence.
    """
    decisions = [
        assess_finding(attempt.finding) if attempt.finding else None
        for attempt in attempts
    ]
    confirmed = tuple(
        i
        for i, decision in enumerate(decisions)
        if decision and decision.outcome == "confirmed_violation"
    )
    invalid = next((d for d in decisions if d and d.outcome == "invalid_run"), None)
    if execution_error or invalid:
        outcome, reason = "invalid_run", execution_error or invalid.reason
    elif confirmed:
        outcome, reason = "confirmed_violation", "confirmed_findings"
    elif budget_exhausted:
        outcome, reason = "inconclusive", "budget_exhausted"
    elif not attempts:
        outcome, reason = "inconclusive", "no_recorded_probes"
    elif any(decision for decision in decisions):
        outcome, reason = "inconclusive", "unresolved_findings"
    elif not scope_complete:
        outcome, reason = "inconclusive", "scope_incomplete"
    else:
        outcome, reason = "no_finding", "no_violation_within_recorded_scope"
    return AuditDecision(outcome, reason, confirmed, scope_complete, budget_exhausted)
