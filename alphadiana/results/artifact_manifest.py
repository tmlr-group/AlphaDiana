"""Stable artifact file aliases shared by result writers and harnesses."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def add_artifact_file_refs(
    artifact_manifest: dict[str, Any] | None,
    **file_refs: str | None,
) -> dict[str, Any]:
    """Merge stable file aliases into ``artifact_manifest['files']``."""
    manifest = deepcopy(artifact_manifest) if isinstance(artifact_manifest, dict) else {}
    files = manifest.setdefault("files", {})
    for key, value in file_refs.items():
        if isinstance(value, str) and value.strip():
            files[key] = value
    return manifest
