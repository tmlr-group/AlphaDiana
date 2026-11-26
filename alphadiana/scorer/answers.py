"""Published import path for answer candidate extraction."""

import sys

from alphadiana.scorer import answer_candidates

sys.modules[__name__] = answer_candidates
