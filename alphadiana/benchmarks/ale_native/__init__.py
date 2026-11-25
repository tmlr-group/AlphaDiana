"""Compatibility imports for the ALE-Bench native profile."""

import sys

from ..ale.ale_native import official, process, profile

PROFILE = profile.PROFILE
NativeALEProfile = profile.NativeALEProfile

sys.modules[__name__ + ".official"] = official
sys.modules[__name__ + ".process"] = process
sys.modules[__name__ + ".profile"] = profile

__all__ = ["PROFILE", "NativeALEProfile"]
