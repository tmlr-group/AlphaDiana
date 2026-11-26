"""Historical module path for the HLE-Verified benchmark and scorer."""

import sys

from alphadiana.benchmarks.hle import verified

sys.modules[__name__] = verified
