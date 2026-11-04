"""Public reader for Diana's native Pi/DeepSeek capture records.

The producer remains the native harness's AgentResponse metadata. This port does
not score evidence or authenticate a caller's expected policy/model identity.
Importing the version gate does not load the capture implementation or runtime.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alphadiana.harness._internal.capture_records import TrainingCapture

NATIVE_CAPTURE_API_VERSION = 1

__all__ = ["NATIVE_CAPTURE_API_VERSION", "TrainingCapture"]


def __getattr__(name: str):
    if name == "TrainingCapture":
        from alphadiana.harness._internal.capture_records import TrainingCapture

        return TrainingCapture
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
