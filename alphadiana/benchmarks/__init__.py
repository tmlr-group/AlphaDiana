"""Dataset contracts; built-ins are composed by workflows.setup.components."""

from pkgutil import extend_path
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import BenchmarkRegistry

__path__ = extend_path(__path__, __name__)

__all__ = ["Benchmark", "BenchmarkTask", "BenchmarkRegistry"]
