"""Atomic Bio ranking comparisons evaluated behind one test-once claim."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .ledger import TestOnceLedger, ValidationBudget
from .metrics import AggregateMetrics
from .models import EvaluationKey, RankingRow, RankingSubmission
from .sandbox import AggregateRunner, run_aggregate


@dataclass(frozen=True)
class FinalEvaluationResult:
    initial: AggregateMetrics
    final: AggregateMetrics
    controls: Mapping[str, AggregateMetrics]
    receipt: str


@dataclass(frozen=True)
class FinalEvaluationBundle:
    """Evaluate initial, final, and controls in one protected invocation."""

    runner: AggregateRunner
    ledger: TestOnceLedger
    scope: str
    evaluation_index: tuple[EvaluationKey, ...]

    def evaluate(
        self,
        *,
        initial: RankingSubmission | Iterable[RankingRow | Mapping[str, object]],
        final: RankingSubmission | Iterable[RankingRow | Mapping[str, object]],
        controls: Mapping[str, RankingSubmission | Iterable[RankingRow | Mapping[str, object]]],
    ) -> FinalEvaluationResult:
        submissions = {
            "initial": _validated(initial, self.evaluation_index),
            "final": _validated(final, self.evaluation_index),
        }
        for name, submission in controls.items():
            if name in {"initial", "final"}:
                raise ValueError("control names initial and final are reserved")
            if not name or any(not (char.isalnum() or char in "_-") for char in name):
                raise ValueError("control names must be non-empty safe identifiers")
            submissions[f"control_{name}"] = _validated(submission, self.evaluation_index)

        # Validate everything before burning the test, but claim before crossing
        # the evaluator boundary. A runner crash therefore consumes the test.
        receipt = self.ledger.claim(self.scope)
        aggregates = run_aggregate(self.runner, submissions)
        control_results = {
            name.removeprefix("control_"): value
            for name, value in aggregates.items()
            if name.startswith("control_")
        }
        return FinalEvaluationResult(
            initial=aggregates["initial"],
            final=aggregates["final"],
            controls=MappingProxyType(control_results),
            receipt=receipt,
        )


def evaluate_validation(
    runner: AggregateRunner,
    budget: ValidationBudget,
    submission: RankingSubmission,
) -> AggregateMetrics:
    """Consume one validation claim before invoking the evaluator."""
    budget.claim()
    return run_aggregate(runner, {"validation": submission})["validation"]


def _validated(
    value: RankingSubmission | Iterable[RankingRow | Mapping[str, object]],
    index: tuple[EvaluationKey, ...],
) -> RankingSubmission:
    if isinstance(value, RankingSubmission):
        # Re-validate to prevent a directly constructed instance bypassing coverage.
        return RankingSubmission.validate(value.rows, index)
    return RankingSubmission.validate(value, index)
