"""Historical import for the Apollo harness and serialized agent types."""

import sys

from alphadiana.harness.apollo import agent

sys.modules[__name__] = agent
