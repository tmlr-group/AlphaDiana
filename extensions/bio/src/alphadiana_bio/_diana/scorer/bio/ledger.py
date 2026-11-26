"""Fail-closed budgets for Bio validation and final-test grading."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path


class EvaluationBudgetExhausted(RuntimeError):
    pass


class TestAlreadyConsumed(RuntimeError):
    __test__ = False

    pass


@dataclass
class ValidationBudget:
    """Thread-safe, claim-before-run validation budget.

    Claims are deliberately not refunded when evaluator execution fails.
    """

    limit: int
    _claimed: int = field(default=0, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit < 0:
            raise ValueError("validation budget limit must be a non-negative integer")

    def claim(self) -> int:
        with self._lock:
            if self._claimed >= self.limit:
                raise EvaluationBudgetExhausted("validation evaluation budget is exhausted")
            self._claimed += 1
            return self._claimed

    @property
    def claimed(self) -> int:
        with self._lock:
            return self._claimed

    @property
    def remaining(self) -> int:
        with self._lock:
            return self.limit - self._claimed


@dataclass(frozen=True)
class TestOnceLedger:
    """Filesystem-backed, process-safe final-test gate."""

    directory: Path
    __test__ = False

    def claim(self, scope: str) -> str:
        if not isinstance(scope, str) or not scope:
            raise ValueError("test scope must be a non-empty string")
        self.directory.mkdir(parents=True, exist_ok=True)
        # The coordinator ledger is outside the agent-visible workflow state.
        # Tighten an existing directory as well as a newly created one.
        os.chmod(self.directory, 0o700)
        digest = hashlib.sha256(scope.encode()).hexdigest()
        target = self.directory / f"{digest}.consumed.json"
        receipt = hashlib.sha256(os.urandom(32)).hexdigest()
        payload = json.dumps(
            {"schema_version": 1, "scope_sha256": digest, "receipt": receipt},
            separators=(",", ":"),
        ).encode()
        try:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise TestAlreadyConsumed(
                "final test has already been consumed for this scope"
            ) from None
        # The claim exists before any evaluator can run. A crash at any point below
        # remains consumed; never delete or rewrite this file as recovery.
        try:
            written = 0
            while written < len(payload):
                written += os.write(descriptor, payload[written:])
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        directory_fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return receipt

    def consumed(self, scope: str) -> bool:
        digest = hashlib.sha256(scope.encode()).hexdigest()
        return (self.directory / f"{digest}.consumed.json").is_file()
