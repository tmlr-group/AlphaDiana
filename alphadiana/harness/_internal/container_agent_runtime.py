"""Compatibility alias for :mod:`alphadiana.harness._native.container_runtime`."""

import sys as _sys
from importlib import import_module as _import_module

_sys.modules[__name__] = _import_module('alphadiana.harness._native.container_runtime')
