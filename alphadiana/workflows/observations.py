"""Compatibility alias for capability-owned evaluation observations."""
import sys as _sys
from importlib import import_module as _import_module
_sys.modules[__name__] = _import_module("alphadiana.measurement.observations")
