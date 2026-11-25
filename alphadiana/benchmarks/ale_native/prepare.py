"""Compatibility entry point for the ALE-Bench native prepare module."""

import importlib
import runpy
import sys

_CANONICAL = "alphadiana.benchmarks.ale.ale_native.prepare"

if __name__ == "__main__":
    runpy.run_module(_CANONICAL, run_name="__main__", alter_sys=True)
else:
    sys.modules[__name__] = importlib.import_module(_CANONICAL)
