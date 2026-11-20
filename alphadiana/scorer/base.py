"""Base classes for scoring agent responses."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ScorerSpec:
    name: str
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoreResult:
    """Result of scoring an agent response against the expected answer."""

    correct: bool | None
    score: float | None
    expected: Any
    predicted: Any
    rationale: str = ""
    metadata: dict = field(default_factory=dict)


class Scorer(ABC):
    """Abstract base class for answer scorers."""

    requires_environment: bool = False

    def score_contract(self) -> dict:
        """Declare the score domain; existing scorers retain binary reporting."""
        return {"schema_version": 1, "kind": "binary", "primary_metric": "accuracy"}

    def rescore(self, task, response, *, artifacts) -> ScoreResult:
        """Re-evaluate saved output; override when verifier state needs restoration."""
        return self.score(task, response)

    @property
    @abstractmethod
    def name(self) -> str:
        """Name of this scorer."""
        ...

    @classmethod
    def resolve_config(cls, config: dict) -> dict:
        """Resolve public defaults before freezing a reproducible execution."""
        return dict(config)

    def setup(self, config: dict) -> None:
        """Initialize the scorer with the given configuration.

        Override in subclasses that require configuration.
        """
        pass

    def teardown(self) -> None:
        """Release resources owned by this scorer; safe to call more than once."""
        pass

    def validate_task(self, task) -> None:
        """Check task-bound requirements before dispatching paid agent work."""
        pass

    @abstractmethod
    def score(self, task, response) -> ScoreResult:
        """Score *response* against *task* and return a ScoreResult.

        Parameters
        ----------
        task:
            A ``BenchmarkTask`` (or compatible object) containing the expected
            answer and any other task metadata.
        response:
            An ``AgentResponse`` (or compatible object) containing the
            predicted answer produced by the agent.
        """
        ...
