"""Dataset contracts; built-ins are discovered explicitly by engine.components."""

from pkgutil import extend_path
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import BenchmarkRegistry

__path__ = extend_path(__path__, __name__)

__all__ = ["Benchmark", "BenchmarkTask", "BenchmarkRegistry"]
