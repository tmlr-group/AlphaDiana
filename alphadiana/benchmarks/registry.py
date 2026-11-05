"""Benchmark registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.benchmarks.base import Benchmark


class BenchmarkRegistry(_Registry["Benchmark"]):
    """Independent benchmark namespace; replacement registration is supported."""

    _registry: dict[str, type[Benchmark]] = {}
    _label = "Benchmark"

    @classmethod
    def register(cls, name: str, benchmark_cls: type[Benchmark]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, benchmark_cls)


def register_benchmark(name: str):
    """Register a benchmark implementation under its stable configuration key."""
    return BenchmarkRegistry.decorator(name)


# Established trusted pickle/reflection names remain supported by setup exports.
BenchmarkRegistry.__module__ = "alphadiana.workflows.components"
register_benchmark.__module__ = "alphadiana.workflows.components"
