"""Scorer contracts and lazy discovery helpers."""

from importlib import import_module

__all__ = ["ScoreResult", "Scorer", "ScorerRegistry"]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = (
        "alphadiana.workflows.components"
        if name == "ScorerRegistry"
        else "alphadiana.scorer.base"
    )
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value


def create(metric: str, **config):
    """Describe a scorer without shadowing this established package namespace."""
    from alphadiana.api import scorer

    return scorer(metric, **config)
