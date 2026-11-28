"""Frozen Studio subject adapter; generation admission lives in generation."""

from importlib import import_module

__all__ = ['StudioAgent']


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.agent"), name)
    globals()[name] = value
    return value
