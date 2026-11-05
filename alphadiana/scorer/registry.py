"""Scorer registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.scorer.base import Scorer


class ScorerRegistry(_Registry["Scorer"]):
    """Independent scorer namespace; replacement registration is supported."""

    _registry: dict[str, type[Scorer]] = {}
    _label = "Scorer"

    @classmethod
    def register(cls, name: str, scorer_cls: type[Scorer]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, scorer_cls)

    @classmethod
    def _missing_message(cls, name: str) -> str:
        available = ", ".join(cls.list()) or "(none)"
        return f"Scorer '{name}' is not registered. Available: {available}"


def register_scorer(name: str):
    """Register a scorer implementation under its stable configuration key."""
    return ScorerRegistry.decorator(name)


# Established trusted pickle/reflection names remain supported by setup exports.
ScorerRegistry.__module__ = "alphadiana.workflows.components"
register_scorer.__module__ = "alphadiana.workflows.components"
