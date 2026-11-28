"""Lazy public benchmark catalog, packaging, and evaluation operations."""
from importlib import import_module

BENCHMARK_COMMAND_API_VERSION = 1
_EXPORTS = {
    "prepare_evox_catalog": ("skydiscover.catalog", "prepare_catalog"),
    "supported_evox_catalog_tasks": ("skydiscover.catalog", "supported_catalog_tasks"),
    "evaluate_math_files": ("math_optimization.evaluate", "evaluate_files"),
    "materialize_math_pack": ("math_optimization.pack", "materialize"),
    "MATH_OPTIMIZATION_TASKS": ("math_optimization.pack", "TASKS"),
}
__all__ = ["BENCHMARK_COMMAND_API_VERSION", *_EXPORTS]


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    module, attribute = _EXPORTS[name]
    return getattr(import_module(f"alphadiana.benchmarks.{module}"), attribute)
