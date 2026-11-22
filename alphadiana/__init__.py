"""AlphaDiana: composable execution, measurement, and evidence analysis."""

from importlib import import_module
from pathlib import Path

# Let Python discover the historical Bio package in the compatibility directory.
# Keep the regular package path first so current modules take precedence.
__path__.append(str(Path(__file__).with_name("services") / "_compat"))

__version__ = "0.2.3"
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
