"""Versioned public operations for Diana-owned native harness runtimes.

The implementation remains private. Importing this port starts no runtime and
does not import optional process, model, or training dependencies.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alphacore.execution.container_runtime.podman_cli import PodmanCLI

NATIVE_HARNESS_API_VERSION = 1

__all__ = [
    "NATIVE_HARNESS_API_VERSION",
    "cleanup_podman_execution",
    "cleanup_process_execution",
    "relative_file",
    "remove_container",
    "tree_digest",
    "validate_config",
    "validate_pi_runtime_settings",
    "validate_pi_final_response_retries",
    "validate_pi_harness_bundle",
    "validate_process_settings",
]


def validate_config(config: dict, *, harness: str = "pi") -> None:
    """Validate the existing Pi or DeepSeek native harness configuration."""
    from alphadiana.harness._native.invocation import validate_config

    validate_config(config, harness=harness)


def validate_pi_runtime_settings(value: dict, config: dict) -> None:
    """Validate the explicit dynamic Pi request policy without starting a runtime."""
    from alphadiana.harness._native.deploy.bridge import validate_pi_runtime_settings

    validate_pi_runtime_settings(value, config)


def validate_pi_final_response_retries(config: dict, harness: str = "pi") -> None:
    """Validate bounded empty-answer recovery without starting a runtime."""
    from alphadiana.harness._native.deploy.bridge import (
        validate_pi_final_response_retries,
    )

    validate_pi_final_response_retries(config, harness)


def validate_pi_harness_bundle(root: str | Path, entry: str = "harness.json") -> dict:
    """Validate an isolated candidate's full Pi harness manifest without execution."""
    from alphadiana.harness._native.deploy.pi_bundle import validate_bundle

    return validate_bundle(Path(root), entry)


def validate_process_settings(config: dict, executable_key: str) -> None:
    """Validate owned process paths and the supported host platform."""
    from alphadiana.harness._native.process import validate_process_settings

    validate_process_settings(config, executable_key)


def relative_file(value: str) -> str:
    """Validate and normalize a candidate's relative POSIX file path."""
    from alphadiana.harness._native.invocation import relative_file

    return relative_file(value)


def tree_digest(root: Path) -> str:
    """Hash candidate file paths, executable modes and content; reject links."""
    from alphadiana.harness._native.invocation import tree_digest

    return tree_digest(root)


def remove_container(runtime: PodmanCLI, container: str) -> None:
    """Stop and remove a caller-owned container with the existing bounded retry."""
    from alphadiana.harness._native.invocation import remove_container

    remove_container(runtime, container)


def cleanup_podman_execution(
    execution_id: str, runtime: PodmanCLI | None = None
) -> None:
    """Reclaim only containers with the exact Diana execution label."""
    from alphadiana.harness._native.invocation import cleanup_execution

    cleanup_execution(execution_id, runtime)


def cleanup_process_execution(execution_id: str, process_root: str | Path) -> None:
    """Reclaim processes from the existing owned execution lease protocol."""
    from alphadiana.harness._native.process import cleanup_execution

    cleanup_execution(execution_id, process_root)
