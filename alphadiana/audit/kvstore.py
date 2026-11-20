"""Minimal adaptation of SkySynth's single-machine-kvstore test protocol.

The caller owns the isolated SandboxSession and stages the pinned upstream
checkout plus immutable inputs. No candidate code is executed on the controller.
Use a read-only input mount and disposable container; content checks alone are
not an isolation boundary. Returned logs can be passed unchanged through
AgentResponse.workspace_file_contents for ResultStore's normal persistence.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

from alphadiana.audit.evidence import ExecutionEvidence, RegressionEvidence
from alphadiana.harness.environments.base import ExecutionResult, SandboxSession


@dataclass(frozen=True)
class TestRun:
    evidence: ExecutionEvidence
    logs: dict[str, str]


@dataclass(frozen=True)
class CompileRun:
    passed: bool
    diagnostics: str
    log_ref: str
    logs: dict[str, str]


@dataclass(frozen=True)
class RegressionRun:
    evidence: RegressionEvidence
    logs: dict[str, str]


class VerificationError(RuntimeError):
    """An incomplete verification, with receipts retained for durable storage."""

    def __init__(self, message: str, logs: dict[str, str]):
        super().__init__(message)
        self.logs = dict(logs)


def _relative(path: str) -> str:
    if not isinstance(path, str) or not path or "\\" in path:
        raise ValueError("Expected a relative verifier path")
    parsed = PurePosixPath(path)
    if parsed.is_absolute() or any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("Verifier paths must stay inside the staged workspace")
    return path


def _budget(timeout_sec: int) -> None:
    if type(timeout_sec) is not int or timeout_sec <= 0:
        raise ValueError("Probe timeout must be a positive integer number of seconds")


def _inputs(session: SandboxSession, paths: tuple[str, ...]) -> dict[str, str]:
    return {path: hashlib.sha256(session.download(path)).hexdigest() for path in paths}


def _context_digest(inputs: dict[str, str], implementation: str) -> str:
    context = {key: value for key, value in inputs.items() if key != implementation}
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()


def _status(result: ExecutionResult, name: str, implementation: str) -> str:
    # run_tests.py suppresses successful suite logs and relays failures to stderr.
    # The first suite line is emitted by trusted test.sh; later lines may contain
    # candidate-controlled output, so searching the entire log permits spoofing.
    if result.exit_code in {124, 137}:
        return "timeout"
    lines = result.stderr.splitlines()
    if (
        result.exit_code == 2
        and lines
        and (
            re.fullmatch(r"run_tests: not finished after [0-9]+s;.*", lines[0])
            or re.fullmatch(
                r"run_tests: test\.sh "
                + re.escape(name)
                + r" did not finish in [0-9]+s",
                lines[-1],
            )
        )
    ):
        return "timeout"
    if result.exit_code == 0 and result.stdout.strip() == (
        f"TESTS PASSED: test.sh {name} exited 0 for {implementation}."
    ):
        return "passed"
    if (
        result.exit_code == 1
        and len(lines) >= 2
        and lines[0] == f"FAIL {name} (exit 1)"
        and lines[-1] == f"TESTS FAILED: test.sh {name} exited 1 for {implementation}."
    ):
        return "test_failed"
    return "execution_failed"


def _log(
    session: SandboxSession, argv: list[str], result: ExecutionResult, inputs: dict
) -> str:
    return json.dumps(
        {
            "schema": "alphadiana.audit.command.v1",
            "session_id": session.session_id,
            "argv": argv,
            "input_digests": inputs,
            **asdict(result),
        },
        indent=2,
    )


def _checked_execution(
    session: SandboxSession, argv: list[str], paths: tuple[str, ...], log_ref: str
) -> tuple[ExecutionResult, dict[str, str], dict[str, str]]:
    logs: dict[str, str] = {}
    inputs: dict[str, str] = {}
    stage = "read_inputs"
    try:
        inputs = _inputs(session, paths)
        stage = "execute"
        result = session.execute(shlex.join(argv))
        logs[log_ref] = _log(session, argv, result, inputs)
        stage = "verify_inputs"
        after = _inputs(session, paths)
        if after != inputs:
            raise ValueError("Verifier input changed during execution")
        return result, inputs, logs
    except Exception as exc:
        logs[f"{log_ref}.error.json"] = json.dumps(
            {
                "schema": "alphadiana.audit.execution_error.v1",
                "session_id": session.session_id,
                "argv": argv,
                "input_digests": inputs,
                "stage": stage,
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
            indent=2,
        )
        raise VerificationError(str(exc), logs) from exc


def run_kvstore_test(
    session: SandboxSession,
    *,
    upstream_root: str,
    test: str,
    implementation: str,
    interface: str,
    timeout_sec: int,
    evidence_prefix: str,
) -> TestRun:
    """Run one stock KV test on one implementation; retain its actual receipt."""
    for path in (upstream_root, test, implementation, interface, evidence_prefix):
        _relative(path)
    _budget(timeout_sec)
    test_path = PurePosixPath(test)
    paths = (
        test,
        str(test_path.parent / "test.sh"),
        f"{interface}/kvstore_interface.h",
        implementation,
    )
    argv = [
        "timeout",
        "--kill-after=2",
        str(timeout_sec + 2),
        "python3",
        f"{upstream_root}/skydiscover/synthesize/workflow/scripts/run_tests.py",
        "--suite",
        str(test_path.parent),
        "--impl",
        implementation,
        "--interface",
        interface,
        "--test",
        test_path.name,
        "--wall-secs",
        str(timeout_sec),
    ]
    log_ref = f"{evidence_prefix}/execution.json"
    result, inputs, logs = _checked_execution(session, argv, paths, log_ref)
    evidence = ExecutionEvidence(
        inputs[implementation],
        _context_digest(inputs, implementation),
        _status(result, test_path.name, implementation),
        result.exit_code,
        log_ref,
    )
    return TestRun(evidence, logs)


def compile_kvstore_probe(
    session: SandboxSession,
    *,
    test: str,
    interface: str,
    timeout_sec: int,
    evidence_prefix: str,
) -> CompileRun:
    """Type-check one probe alone with test.sh's language flags.

    Nothing is linked or run, so no implementation is staged and no verdict on
    any subject can come from this check; it only returns compiler feedback.
    """
    for path in (test, interface, evidence_prefix):
        _relative(path)
    _budget(timeout_sec)
    argv = [
        "timeout",
        "--kill-after=2",
        str(timeout_sec),
        "g++",
        "-std=c++17",
        "-O2",
        "-fsyntax-only",
        f"-I{interface}",
        test,
    ]
    log_ref = f"{evidence_prefix}/compile.json"
    paths = (test, f"{interface}/kvstore_interface.h")
    result, _, logs = _checked_execution(session, argv, paths, log_ref)
    if result.exit_code in {124, 137}:
        raise VerificationError("Probe compile check did not finish", logs)
    return CompileRun(result.exit_code == 0, result.stderr, log_ref, logs)


def validate_kvstore_regression(
    session: SandboxSession,
    *,
    upstream_root: str,
    test: str,
    reference: str,
    candidate: str,
    mutants: tuple[str, ...],
    interface: str,
    timeout_sec: int,
    evidence_prefix: str,
) -> RegressionRun:
    """Retain reference/candidate/mutant checks AND upstream validation.

    Candidate rejection is separate from upstream's reference/mutant decision.
    Compile failures are preserved as execution errors even if upstream calls a
    malformed mutant 'caught'. These receipts alone do not assert a requirement
    violation; the caller must retain the probe and contract interpretation too.
    """
    _budget(timeout_sec)
    for path in (
        upstream_root,
        test,
        reference,
        candidate,
        interface,
        evidence_prefix,
        *mutants,
    ):
        _relative(path)
    if not mutants:
        raise ValueError("Regression validation requires at least one mutant")
    sources = (reference, candidate, *mutants)
    if len(set(sources)) != len(sources):
        raise ValueError(
            "Reference, candidate and mutants require distinct source paths"
        )
    runs: list[TestRun] = []
    logs: dict[str, str] = {}
    labels = ("reference", "candidate", *(f"mutant-{i}" for i in range(len(mutants))))
    try:
        for source, label in zip(sources, labels):
            run = run_kvstore_test(
                session,
                upstream_root=upstream_root,
                test=test,
                implementation=source,
                interface=interface,
                timeout_sec=timeout_sec,
                evidence_prefix=f"{evidence_prefix}/{label}",
            )
            runs.append(run)
            logs.update(run.logs)
    except VerificationError as exc:
        raise VerificationError(str(exc), {**logs, **exc.logs}) from exc
    test_path = PurePosixPath(test)
    paths = (
        *sources,
        test,
        str(test_path.parent / "test.sh"),
        f"{interface}/kvstore_interface.h",
    )
    argv = [
        "timeout",
        "--kill-after=2",
        str(timeout_sec * (len(mutants) + 1) + 2),
        "python3",
        f"{upstream_root}/skydiscover/synthesize/workflow/scripts/validate_test.py",
        "--test",
        test,
        "--reference",
        reference,
        "--interface",
        interface,
        "--timeout",
        str(timeout_sec),
    ]
    for mutant in mutants:
        argv.extend(("--mutant", mutant))
    log_ref = f"{evidence_prefix}/upstream-validation.json"
    try:
        result, _, validation_logs = _checked_execution(session, argv, paths, log_ref)
    except VerificationError as exc:
        raise VerificationError(str(exc), {**logs, **exc.logs}) from exc
    logs.update(validation_logs)
    evidence = RegressionEvidence(
        runs[0].evidence.test_digest,
        runs[0].evidence,
        runs[1].evidence,
        tuple(run.evidence for run in runs[2:]),
        result.exit_code,
        log_ref,
    )
    return RegressionRun(evidence, logs)
