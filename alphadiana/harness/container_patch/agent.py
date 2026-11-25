"""Historical module path for the SWE-bench Docker agent."""

import sys

from alphadiana.harness.swebench_docker import agent

sys.modules[__name__] = agent
