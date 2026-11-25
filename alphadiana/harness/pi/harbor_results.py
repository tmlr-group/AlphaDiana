"""Historical module path for Pi's live Harbor trial helpers."""

import sys

from alphadiana.harness.pi import harbor_trial_support

sys.modules[__name__] = harbor_trial_support
