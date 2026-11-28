"""Historical module path for the EvoX Problems benchmark and scorer."""

import sys

from alphadiana.benchmarks.skydiscover import problems

sys.modules[__name__] = problems
