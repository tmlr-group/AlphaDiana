"""Historical import for the deep research bench builder."""

import sys

from alphadiana.data_preprocess.research import deep_research_bench

sys.modules[__name__] = deep_research_bench
