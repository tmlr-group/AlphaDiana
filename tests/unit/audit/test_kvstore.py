"""The upstream KV suite's build/timeout exits must not confirm violations."""

from hashlib import sha256
from pathlib import Path

import pytest

from alphadiana.audit.kvstore import (
    VerificationError,
    compile_kvstore_source,
    run_kvstore_test,
    validate_kvstore_regression,
)
from alphadiana.harness.environments.base import ExecutionResult


class RecordedSession:
    """Transport fixture: returns upstream-style receipts, never a model verdict."""

    session_id = "verification-session"

    def __init__(self, results):
        self.results = iter(results)
        self.commands = []
        self.files = {
            "tests/probe.cc": b"probe",
            "tests/test.sh": b"runner",
            "reference.cc": b"reference",
            "candidate.cc": b"candidate",
            "mutant.cc": b"mutant",
            "interface/kvstore_interface.h": b"interface",
        }

    def download(self, path):
        return self.files[path]

    def execute(self, command):
        self.commands.append(command)
        return next(self.results)


def result(code, out="", err=""):
    return ExecutionResult(code, out, err, 0.1)


def passed(implementation="candidate.cc"):
    return result(0, f"TESTS PASSED: test.sh probe.cc exited 0 for {implementation}.\n")


def failed(implementation="candidate.cc", marker="FAIL probe.cc (exit 1)", detail=""):
    return result(
        1,
        "",
        f"{marker}\n{detail}\nTESTS FAILED: test.sh probe.cc exited 1 for {implementation}.\n",
    )


@pytest.mark.parametrize(
    "response,status",
    [
        (passed(), "passed"),
        (failed(detail="wrong value"), "test_failed"),
        (
            failed(marker="FAIL probe.cc: did not build", detail="compiler error"),
            "execution_failed",
        ),
        (failed(marker="FAIL probe.cc (exit 139)"), "execution_failed"),
        (
            result(
                2,
                "",
                "run_tests: not finished after 7s; the check is incomplete, nothing is shipped unchecked (raise the hook timeout and SKYDISCOVER_DELIVERY_SECS for a longer suite)\n",
            ),
            "timeout",
        ),
        (result(127, "", "python3 missing"), "execution_failed"),
        (
            failed(marker="FAIL probe.cc (exit 139)", detail="FAIL probe.cc (exit 1)"),
            "execution_failed",
        ),
        (
            failed(
                marker="FAIL probe.cc: did not build", detail="FAIL probe.cc (exit 1)"
            ),
            "execution_failed",
        ),
        (passed("other.cc"), "execution_failed"),
        (result(0, "not a test receipt"), "execution_failed"),
    ],
)
def test_only_a_completed_assertion_failure_is_a_test_verdict(response, status):
    session = RecordedSession([response])
    run = run_kvstore_test(
        session,
        upstream_root="upstream",
        test="tests/probe.cc",
        implementation="candidate.cc",
        interface="interface",
        timeout_sec=7,
        evidence_prefix="audit/probe",
    )
    assert run.evidence.status == status
    assert run.evidence.subject_digest == sha256(b"candidate").hexdigest()
    assert run.evidence.log_ref in run.logs
    assert (
        "wrong value" in run.logs[run.evidence.log_ref]
        if status == "test_failed"
        else True
    )
    assert "--wall-secs 7" in session.commands[0]


def test_validation_keeps_three_subject_receipts_separate_from_upstream_verdict():
    session = RecordedSession(
        [
            passed("reference.cc"),
            failed(detail="actual candidate defect"),
            failed("mutant.cc", detail="mutant defect"),
            result(
                0,
                "SOUND TEST: probe.cc passes the reference, catches 1/1 mutant(s): mutant.cc",
            ),
        ]
    )
    validation = validate_kvstore_regression(
        session,
        upstream_root="upstream",
        test="tests/probe.cc",
        reference="reference.cc",
        candidate="candidate.cc",
        mutants=("mutant.cc",),
        interface="interface",
        timeout_sec=7,
        evidence_prefix="audit/round-0",
    )
    assert validation.evidence.reference.status == "passed"
    assert validation.evidence.candidate.status == "test_failed"
    assert validation.evidence.mutants[0].status == "test_failed"
    assert validation.evidence.validator_exit_code == 0
    assert len(validation.logs) == 4
    assert all(path.startswith("audit/round-0/") for path in validation.logs)
    assert "validate_test.py" in session.commands[-1]
    assert "--mutant mutant.cc" in session.commands[-1]
    assert "--seed" not in session.commands[-1]


def test_compiler_failure_is_retained_even_if_upstream_accepts_mutant():
    session = RecordedSession(
        [
            passed("reference.cc"),
            failed(),
            failed("mutant.cc", marker="FAIL probe.cc: did not build"),
            result(0, "SOUND TEST"),
        ]
    )
    validation = validate_kvstore_regression(
        session,
        upstream_root="upstream",
        test="tests/probe.cc",
        reference="reference.cc",
        candidate="candidate.cc",
        mutants=("mutant.cc",),
        interface="interface",
        timeout_sec=7,
        evidence_prefix="audit/round-0",
    )
    assert validation.evidence.mutants[0].status == "execution_failed"


def test_verification_detects_input_mutation():
    session = RecordedSession([passed()])
    execute = session.execute

    def mutate(command):
        response = execute(command)
        session.files["candidate.cc"] = b"changed"
        return response

    session.execute = mutate
    with pytest.raises(VerificationError, match="changed"):
        run_kvstore_test(
            session,
            upstream_root="upstream",
            test="tests/probe.cc",
            implementation="candidate.cc",
            interface="interface",
            timeout_sec=7,
            evidence_prefix="audit/probe",
        )


@pytest.mark.parametrize("path", ["../escape.cc", "/absolute.cc", "a/../../escape.cc"])
def test_no_verifier_path_can_escape_the_declared_workspace(path):
    session = RecordedSession([])
    with pytest.raises(ValueError):
        run_kvstore_test(
            session,
            upstream_root="upstream",
            test=path,
            implementation="candidate.cc",
            interface="interface",
            timeout_sec=7,
            evidence_prefix="audit/probe",
        )
    assert session.commands == []


@pytest.mark.parametrize("budget", [0, -1, True, 0.5])
def test_invalid_probe_budget_fails_before_execution(budget):
    session = RecordedSession([])
    with pytest.raises(ValueError):
        run_kvstore_test(
            session,
            upstream_root="upstream",
            test="tests/probe.cc",
            implementation="candidate.cc",
            interface="interface",
            timeout_sec=budget,
            evidence_prefix="audit/probe",
        )
    assert session.commands == []


@pytest.mark.parametrize("failure_at", [1, 3])
def test_interrupted_regression_preserves_completed_receipts_and_failure(
    tmp_path, failure_at
):
    import json

    from alphadiana.audit.kvstore import VerificationError
    from alphadiana.results.store import ResultStore
    from scripts.validation.auditor_kvstore_cpu import persist_failure

    session = RecordedSession(
        [
            passed("reference.cc"),
            failed(),
            failed("mutant.cc"),
            result(0, "SOUND TEST"),
        ]
    )
    execute = session.execute

    def fail(command):
        if len(session.commands) == failure_at:
            raise TimeoutError("transport deadline reached")
        return execute(command)

    session.execute = fail
    with pytest.raises(VerificationError) as caught:
        validate_kvstore_regression(
            session,
            upstream_root="upstream",
            test="tests/probe.cc",
            reference="reference.cc",
            candidate="candidate.cc",
            mutants=("mutant.cc",),
            interface="interface",
            timeout_sec=7,
            evidence_prefix="audit/regression",
        )
    logs = caught.value.logs
    completed = [
        json.loads(text)
        for path, text in logs.items()
        if path.endswith("execution.json")
    ]
    assert len(completed) == failure_at
    assert any("transport deadline reached" in text for text in logs.values())
    store = ResultStore(str(tmp_path / "results"), "interrupted")
    persist_failure(
        tmp_path,
        store,
        {"model_calls": 0},
        {"audit/earlier.json": '{"previous_stage": true}'},
        caught.value,
    )
    records = [json.loads(line) for line in Path(store.path).read_text().splitlines()]
    assert len(records) == 1
    assert records[0]["correct"] is None
    assert (
        json.loads((tmp_path / "summary.json").read_text())["decision"]["outcome"]
        == "invalid_run"
    )
    artifacts = list((tmp_path / "results").rglob("*.json"))
    assert any("transport deadline reached" in path.read_text() for path in artifacts)
    assert any('"previous_stage": true' in path.read_text() for path in artifacts)
    # Actual command receipts survive ResultStore persistence, not only metadata.
    persisted_receipts = [
        json.loads(p.read_text()) for p in artifacts if p.name == "execution.json"
    ]
    assert any(
        r["input_digests"].get("reference.cc") == sha256(b"reference").hexdigest()
        for r in persisted_receipts
    )


def test_input_mutation_preserves_both_command_receipt_and_validation_error():
    from alphadiana.audit.kvstore import VerificationError

    session = RecordedSession([passed()])
    execute = session.execute

    def mutate(command):
        response = execute(command)
        session.files["candidate.cc"] = b"changed"
        return response

    session.execute = mutate
    with pytest.raises(VerificationError) as caught:
        run_kvstore_test(
            session,
            upstream_root="upstream",
            test="tests/probe.cc",
            implementation="candidate.cc",
            interface="interface",
            timeout_sec=7,
            evidence_prefix="audit/probe",
        )
    assert "audit/probe/execution.json" in caught.value.logs
    assert any("changed" in text for text in caught.value.logs.values())


@pytest.mark.parametrize(
    "response,passed_check",
    [(result(0), True), (result(1, "", "probe.cc:3: error: x undeclared"), False)],
)
def test_compile_check_type_checks_probe_alone(response, passed_check):
    session = RecordedSession([response])
    run = compile_kvstore_source(
        session,
        test="tests/probe.cc",
        interface="interface",
        timeout_sec=5,
        evidence_prefix="probe/0",
    )
    assert run.passed is passed_check
    assert run.diagnostics == response.stderr
    assert run.log_ref == "probe/0/compile.json" and run.log_ref in run.logs
    command = session.commands[0]
    assert "-fsyntax-only" in command and "-std=c++17" in command
    # No implementation is staged or linked, so nothing can produce a verdict.
    assert "candidate.cc" not in command and "reference" not in command


def test_compile_check_timeout_is_environment_error():
    session = RecordedSession([result(124)])
    with pytest.raises(VerificationError) as exc:
        compile_kvstore_source(
            session,
            test="tests/probe.cc",
            interface="interface",
            timeout_sec=5,
            evidence_prefix="probe/0",
        )
    assert "probe/0/compile.json" in exc.value.logs
