"""Compatibility import for the ALE-Bench benchmark and scorer."""

import sys

from .ale import ale_bench

sys.modules[__name__] = ale_bench
