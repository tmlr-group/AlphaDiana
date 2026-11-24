"""AlphaDiana: composable execution, measurement, and evidence analysis."""

from importlib import import_module

from alphadiana._extensions import extension_import_paths

__path__ += extension_import_paths()
__version__ = "0.2.4"
__all__ = [
    "AgentSpec",
    "DatasetSpec",
    "EnvironmentSpec",
    "EvaluationRunner",
    "ScoreResult",
    "Scorer",
    "ScorerSpec",
    "agent",
    "analyzer",
    "dataset",
    "environment",
    "runner",
    "prepare_agent",
    "campaign",
    "scorer",
]


def __getattr__(name):
    """Keep public data imports independent of scoring and runtime discovery."""
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if name == "scorer":
        value = import_module("alphadiana.scorer")
    elif name in {"Scorer", "ScoreResult"}:
        value = getattr(import_module("alphadiana.scorer"), name)
    else:
        value = getattr(import_module("alphadiana.api"), name)
    globals()[name] = value
    return value
