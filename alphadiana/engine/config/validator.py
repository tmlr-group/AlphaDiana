"""Compatibility alias for :mod:`alphadiana.workflows.config.validator`."""

import sys as _sys
from importlib import import_module as _import_module

_sys.modules[__name__] = _import_module("alphadiana.workflows.config.validator")
