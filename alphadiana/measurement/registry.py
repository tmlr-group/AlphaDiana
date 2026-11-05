"""Metric registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.measurement.observations import EvaluationMetric


class MetricRegistry(_Registry["EvaluationMetric"]):
    """Independent metric namespace; replacement registration is supported."""

    _registry: dict[str, type[EvaluationMetric]] = {}
    _label = "Metric"

    @classmethod
    def register(cls, name: str, metric_cls: type[EvaluationMetric]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, metric_cls)


def register_metric(name: str):
    """Register a metric implementation under its stable configuration key."""
    return MetricRegistry.decorator(name)


# Established trusted pickle/reflection names remain supported by setup exports.
MetricRegistry.__module__ = "alphadiana.workflows.components"
register_metric.__module__ = "alphadiana.workflows.components"
