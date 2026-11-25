"""Dataset contracts; built-ins are discovered explicitly by engine.components."""
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import BenchmarkRegistry

__all__ = ["Benchmark", "BenchmarkTask", "BenchmarkRegistry"]
