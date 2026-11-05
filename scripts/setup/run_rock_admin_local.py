"""Compatibility entry point for the installation-owned script."""

from importlib import import_module as _import_module
from pathlib import Path as _Path
import runpy as _runpy
import sys as _sys

if __name__ == "__main__":
    _runpy.run_path(
        str(
            _Path(__file__).resolve().parents[2]
            / "install/setup/run_rock_admin_local.py"
        ),
        run_name="__main__",
    )
else:
    _sys.modules[__name__] = _import_module("install.setup.run_rock_admin_local")
