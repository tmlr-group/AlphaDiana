"""Adapt versioned prepared-data answer policies to Diana scoring and replay."""

from __future__ import annotations

from alphadiana.workflows.components import register_scorer
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.formal.registry import require_offline_grader


@register_scorer("prepared_answer")
class PreparedAnswerScorer(Scorer):
    """Dispatch on a private dataset binding without replacing legacy scorers."""

    def __init__(self):
        self._grader_id: str | None = None

    @property
    def name(self) -> str:
        return "prepared_answer"

    def setup(self, config: dict) -> None:
        if set(config) - {"grader_id"}:
            raise ValueError("prepared_answer accepts only an optional grader_id")
        self._grader_id = config.get("grader_id")
        if self._grader_id is not None:
            if not isinstance(self._grader_id, str) or not self._grader_id:
                raise ValueError("grader_id must be nonempty text")
            require_offline_grader(self._grader_id)

    def _grader(self, task):
        declared = task.metadata.get("grader_id")
        if declared is not None and self._grader_id is not None and declared != self._grader_id:
            raise ValueError("configured grader_id conflicts with the prepared task")
        grader_id = declared or self._grader_id
        if not isinstance(grader_id, str) or not grader_id:
            raise ValueError("prepared_answer requires a private grader_id binding")
        grader = require_offline_grader(grader_id)
        protocol = getattr(grader, "protocol", None)
        if not isinstance(protocol, str) or not protocol:
            raise ValueError("prepared_answer requires a versioned grader protocol")
        expected = task.metadata.get("grader_protocol")
        if expected is not None and expected != protocol:
            raise ValueError(f"prepared grader protocol changed: recorded {expected!r}, current {protocol!r}")
        return grader

    def validate_task(self, task) -> None:
        self._grader(task)

    def score(self, task, response) -> ScoreResult:
        grader = self._grader(task)
        predicted = grader.extract(None if response.answer is None else str(response.answer))
        expected = None if task.ground_truth is None else str(task.ground_truth)
        verdict = grader.grade(predicted, expected)
        return ScoreResult(
            correct=verdict,
            score=None if verdict is None else float(verdict),
            expected=expected,
            predicted=predicted,
            rationale="No scoreable answer" if verdict is None else "Prepared answer policy",
            metadata={"grader_id": grader.grader_id, "protocol": grader.protocol, "verdict": verdict},
        )
