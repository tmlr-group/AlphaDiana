"""Compatibility alias for the canonical evaluation application service."""

import sys
from alphadiana.evaluation_service import sandbox_manager as _implementation

sys.modules[__name__] = _implementation
