"""Canonical relative names for result files."""

from pathlib import Path


def relative_result_path(name: str, *, label: str) -> Path:
    """Keep hierarchical names without allowing ambiguous path components."""
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ValueError(f"{label} must be a non-empty relative path")
    if any(part in {"", ".", ".."} for part in name.split("/")):
        raise ValueError(f"{label} must be a canonical relative path")
    return Path(name)


def checked_result_path(root: Path, relative: Path) -> Path:
    """Reject existing links anywhere below an authorized result root."""
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("Result destination must stay within its authorized directory")
    path = root
    for component in relative.parts:
        path /= component
        if path.is_symlink():
            raise ValueError("Result destination must not use symbolic links")
    return path
