"""Historical module path for the EvoX Problems benchmark and scorer."""

import sys

from alphadiana.benchmarks.evox import problems

sys.modules[__name__] = problems
