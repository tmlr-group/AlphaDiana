"""Versioned, lazy offline analysis command operations."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alphadiana.analysis.commands.action_space import analyze as action_space
    from alphadiana.analysis.commands.behavior_insights import (
        analyze as behavior_insights,
    )
    from alphadiana.analysis.commands.gpqa_trajectories import (
        analyze as gpqa_trajectories,
    )

ANALYSIS_COMMAND_API_VERSION = 1
__all__ = [
    "ANALYSIS_COMMAND_API_VERSION",
    "action_space",
    "behavior_insights",
    "gpqa_trajectories",
]


def __getattr__(name):
    if name not in {"action_space", "behavior_insights", "gpqa_trajectories"}:
        raise AttributeError(name)
    return import_module(f"alphadiana.analysis.commands.{name}").analyze
