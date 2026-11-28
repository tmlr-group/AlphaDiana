"""Apollo robotics runtime; retain late hooks from the published facade."""

from __future__ import annotations

import sys

_FACADE_MODULE = "alphadiana.integrations.apollo.robotics"


def facade_attr(name: str, current, original=None):
    """Resolve a hook through the loaded facade if it was monkeypatched there."""
    facade = sys.modules.get(_FACADE_MODULE)
    if facade is None:
        return current
    value = getattr(facade, name, current)
    if original is not None and value is original:
        return current
    return value
