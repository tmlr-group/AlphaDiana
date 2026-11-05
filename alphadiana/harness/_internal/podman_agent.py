"""Compatibility alias for the canonical native invocation implementation."""

import sys as _sys
from importlib import import_module as _import_module

_sys.modules[__name__] = _import_module(
    "alphadiana.harness._internal.native_invocation"
)
