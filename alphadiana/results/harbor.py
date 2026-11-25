"""Historical import for the Terminus saved ATIF evidence reader."""

import sys

from alphadiana.harness.terminus2 import harbor_evidence

sys.modules[__name__] = harbor_evidence
