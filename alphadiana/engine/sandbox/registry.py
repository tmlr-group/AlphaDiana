"""Sandbox registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.engine.sandbox.base import Sandbox


class SandboxRegistry(_Registry["Sandbox"]):
    """Independent sandbox namespace; replacement registration is supported."""

    _registry: dict[str, type[Sandbox]] = {}
    _label = "Sandbox"

    @classmethod
    def register(cls, name: str, sandbox_cls: type[Sandbox]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, sandbox_cls)


def register_sandbox(name: str):
    """Register a sandbox implementation under its stable configuration key."""
    return SandboxRegistry.decorator(name)



# Historical workflow/engine pickle globals still resolve through setup re-exports.
# Canonical reflection uses this existing capability module without importing workflows.
