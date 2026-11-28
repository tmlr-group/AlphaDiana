"""Compatibility import for the shared Apollo admission and evidence contract."""

import sys

from alphadiana.results import apollo_boundary

sys.modules[__name__] = apollo_boundary
