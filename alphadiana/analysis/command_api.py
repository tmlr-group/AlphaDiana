"""Versioned, lazy offline analysis command operations."""
from importlib import import_module

ANALYSIS_COMMAND_API_VERSION = 1
__all__ = ["ANALYSIS_COMMAND_API_VERSION", "action_space", "behavior_insights", "gpqa_trajectories"]


def __getattr__(name):
    if name not in {"action_space", "behavior_insights", "gpqa_trajectories"}:
        raise AttributeError(name)
    return import_module(f"alphadiana.analysis.commands.{name}").analyze
