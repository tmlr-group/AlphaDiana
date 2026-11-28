"""Published compatibility entry point; implementation belongs to the Apollo harness."""

import sys

from alphadiana.harness.apollo.robotics import direct_vla as _implementation

sys.modules[__name__] = _implementation
