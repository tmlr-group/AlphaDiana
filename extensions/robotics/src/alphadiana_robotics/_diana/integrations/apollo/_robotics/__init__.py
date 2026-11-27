"""Private implementation package for the ``apollo.robotics`` facade.

Public callers must import from ``alphadiana.integrations.apollo.robotics``.
This package is organized as a strict acyclic DAG and never imports the
facade module; ``facade_attr`` performs a late ``sys.modules`` lookup so
tests that monkeypatch hooks on the facade remain compatible.
"""

from __future__ import annotations

import sys

_FACADE_MODULE = f"{__name__.rsplit('.', 1)[0]}.robotics"


def facade_attr(name: str, current, original=None):
    """Resolve a hook through the loaded facade if it was monkeypatched there."""
    facade = sys.modules.get(_FACADE_MODULE)
    if facade is None:
        return current
    value = getattr(facade, name, current)
    if original is not None and value is original:
        return current
    return value
