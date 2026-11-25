"""Historical import for the deep research datasets builder."""

import sys

from alphadiana.data_preprocess.research import deep_research_datasets

sys.modules[__name__] = deep_research_datasets
