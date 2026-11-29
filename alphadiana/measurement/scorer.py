"""Evaluator-owned Diana scorer that runs a reference-free measurement agent.

Register through EvaluationEnvelope.imports. Solver outputs enter an allowlist
projection; task.ground_truth is never read. Calibration use is evaluator-only.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from alphadiana.results.trace import normalize_persisted_trajectory
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry

from .contracts import MEASUREMENT_SCOPES, project_solver_record
from .runtime import MeasurementConfig, MeasurementJudge

REFERENCE_FREE_SCORER = "reference_free_measurement"


class InvalidMeasurementError(RuntimeError):
    """Diana records a scorer failure with no correctness label or numeric score."""

    error_type = "measurement_scorer_error"

    def __init__(self, result) -> None:
        super().__init__(f"Invalid measurement: {result.invalid_reason}")
        self.metadata = result.to_dict()
        self.reason = result.invalid_reason
        if result.invalid_reason == "provider_error":
            self.error_type = "measurement_provider_error"


class ReferenceFreeScorer(Scorer):
    @property
    def name(self) -> str:
        return REFERENCE_FREE_SCORER

    def setup(self, config: dict) -> None:
        options = dict(config)
        output = options.pop("output_dir", None)
        if not isinstance(output, str) or not output.strip():
            raise ValueError("measurement scorer requires a private output_dir")
        self._output = Path(output)
        self._scope = options.pop("scope", "calibration")
        if self._scope not in MEASUREMENT_SCOPES:
            raise ValueError("unsupported measurement scope")
        self._dataset_revision = options.pop("dataset_revision", None)
        self._answer_type = options.pop("answer_type", None)
        arm = options.pop("arm", "pi")
        credential = options.pop("api_key", "")
        self._judge = MeasurementJudge(MeasurementConfig(**options), arm=arm, api_key=credential)

    def score(self, task, response) -> ScoreResult:
        metadata = getattr(task, "metadata", {}) or {}
        request = project_solver_record(
            {
                "task_id": metadata.get("item_id", task.task_id),
                "sample_index": metadata.get("sample_index", 0),
                "problem": task.problem,
                "predicted": response.answer,
                "answer_type": self._answer_type or metadata.get("answer_type"),
                "trajectory": normalize_persisted_trajectory(response.trajectory),
                "attachments": getattr(task, "attachments", {}),
            },
            dataset_revision=self._dataset_revision or metadata.get("revision"),
            scope=self._scope,
        )
        execution_id = uuid.uuid4().hex
        result = self._judge.judge(
            request, execution_id=execution_id, output_dir=self._output / execution_id
        )
        response.metadata = {
            **(response.metadata or {}),
            "reference_free_measurement": result.to_dict(),
        }
        if not result.valid:
            error = InvalidMeasurementError(result)
            error.partial_response = response
            raise error
        return ScoreResult(
            correct=result.verdict == "correct",
            score=float(result.verdict == "correct"),
            expected=None,
            predicted=response.answer,
            rationale=result.rationale,
            metadata={"reference_free_measurement": result.to_dict()},
        )


ScorerRegistry.register(REFERENCE_FREE_SCORER, ReferenceFreeScorer)
