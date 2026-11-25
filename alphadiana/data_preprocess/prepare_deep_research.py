"""Historical import for the DeepResearch Bench dataset builder."""

import sys

from . import prepare_deep_research_bench

sys.modules[__name__] = prepare_deep_research_bench
