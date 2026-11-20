"""Supported review types. Implementations own saved review state in results."""

from alphadiana.results import review as _review

__all__ = _review.__all__
__getattr__ = _review.__getattr__
