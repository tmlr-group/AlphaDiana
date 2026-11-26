"""Keep the source-hashed benchmark's lazy imports working after the move."""

from .native import PROFILE, NativeALEProfile

__all__ = ["PROFILE", "NativeALEProfile"]
