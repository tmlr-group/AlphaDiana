"""Agent registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.harness.base import Agent


class AgentRegistry(_Registry["Agent"]):
    """Independent agent namespace; replacement registration is supported."""

    _registry: dict[str, type[Agent]] = {}
    _label = "Agent"

    @classmethod
    def register(cls, name: str, agent_cls: type[Agent]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, agent_cls)


def register_agent(name: str):
    """Register a agent implementation under its stable configuration key."""
    return AgentRegistry.decorator(name)


# Established trusted pickle/reflection names remain supported by setup exports.
AgentRegistry.__module__ = "alphadiana.workflows.components"
register_agent.__module__ = "alphadiana.workflows.components"
