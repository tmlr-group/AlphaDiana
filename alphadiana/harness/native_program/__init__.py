"""Public candidate-only native Python execution API.

The implementation and security/resource lifecycle live in ``program``.
Trusted verifiers must remain outside every candidate process.
"""

from .program import (
    NativeProgramConfig,
    NativePythonRunner,
    NativeRuntimeError,
    cleanup_native_processes,
)

__all__ = [
    "NativeProgramConfig",
    "NativePythonRunner",
    "NativeRuntimeError",
    "cleanup_native_processes",
]
