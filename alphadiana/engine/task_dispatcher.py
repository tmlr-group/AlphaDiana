"""Compatibility alias for :mod:`alphadiana.workflows.task_dispatcher`."""

import sys as _sys
from importlib import import_module as _import_module

_sys.modules[__name__] = _import_module("alphadiana.workflows.task_dispatcher")
