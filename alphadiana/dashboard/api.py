"""Supported version-1 alias for the canonical evaluation service API."""

import sys
from alphadiana.evaluation_service import api as _implementation

sys.modules[__name__] = _implementation
