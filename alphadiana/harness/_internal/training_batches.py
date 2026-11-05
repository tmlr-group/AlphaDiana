"""Compatibility alias for :mod:`alphadiana.harness.capture.legacy_batches`."""

import sys as _sys
from importlib import import_module as _import_module

_sys.modules[__name__] = _import_module('alphadiana.harness.capture.legacy_batches')
