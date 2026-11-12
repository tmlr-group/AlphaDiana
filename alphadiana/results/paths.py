"""Canonical relative names for result files."""

from pathlib import Path


def relative_result_path(name: str, *, label: str) -> Path:
    """Keep hierarchical names without allowing ambiguous path components."""
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ValueError(f"{label} must be a non-empty relative path")
    if any(part in {"", ".", ".."} for part in name.split("/")):
        raise ValueError(f"{label} must be a canonical relative path")
    return Path(name)
