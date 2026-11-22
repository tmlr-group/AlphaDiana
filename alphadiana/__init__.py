"""AlphaDiana: composable execution, measurement, and evidence analysis."""

from importlib import import_module
from importlib.machinery import ModuleSpec
from importlib.util import module_from_spec
from pathlib import Path
from sys import modules

# Old imports and `python -m alphadiana.bio.…` resolve only to the compatibility
# package. Register its search path without importing the application services.
_bio_spec = ModuleSpec("alphadiana.bio", loader=None, is_package=True)
_bio_spec.submodule_search_locations = [
    str(Path(__file__).with_name("services") / "_compat" / "bio")
]
bio = modules.setdefault(_bio_spec.name, module_from_spec(_bio_spec))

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
