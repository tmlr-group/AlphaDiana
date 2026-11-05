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



# Historical workflow/engine pickle globals still resolve through setup re-exports.
# Canonical reflection uses this existing capability module without importing workflows.
