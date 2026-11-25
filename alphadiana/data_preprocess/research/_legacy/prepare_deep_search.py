"""Historical import for the deep search builder."""

import sys

from alphadiana.data_preprocess.research import deep_search

sys.modules[__name__] = deep_search
