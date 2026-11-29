"""Compatibility entry point for SkyDiscover ARC catalog preparation."""

import importlib
import runpy
import sys

_CANONICAL = "alphadiana.benchmarks.skydiscover.arc_catalog"

if __name__ == "__main__":
    runpy.run_module(_CANONICAL, run_name="__main__", alter_sys=True)
else:
    sys.modules[__name__] = importlib.import_module(_CANONICAL)
