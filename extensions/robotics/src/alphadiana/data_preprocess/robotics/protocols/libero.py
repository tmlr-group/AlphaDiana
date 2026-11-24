"""Frozen LIBERO-family catalogs and prepared-task protocol rules."""
from __future__ import annotations
import re
from pathlib import Path
from collections.abc import Mapping
from typing import Any
from alphacore.environments.robotics.protocol import RobotProtocolError, RobotEvidenceError
from alphacore.environments.robotics.sources import VERSIONS

class _LiberoProtocolValueError(RobotProtocolError, ValueError):
    """Protocol error that preserves direct-backend ``ValueError`` catches."""


class _LiberoEvidenceValueError(RobotEvidenceError, ValueError):
    """Evidence error that preserves direct-backend ``ValueError`` catches."""


LIBERO_REVISION = VERSIONS["libero"]


LIBEROPRO_REVISION = VERSIONS["liberopro"]


LIBEROPRO_ASSET_REVISION = VERSIONS["liberopro-assets"]


LIBERO_SUITES = (
    "libero_spatial",
    "libero_object",
    "libero_goal",
    "libero_90",
    "libero_10",
)


LIBEROPRO_SUITES = tuple(
    f"{base}_{perturbation}"
    for base in ("libero_goal", "libero_spatial", "libero_10", "libero_object")
    for perturbation in ("object", "swap", "lan", "task")
)


SUITE_HORIZONS = {
    "libero_spatial": 220,
    "libero_object": 280,
    "libero_goal": 300,
    "libero_10": 520,
    "libero_90": 400,
}


def horizon(suite: str) -> int:
    """Return the official policy horizon for a standard or Pro suite."""

    if suite in SUITE_HORIZONS:
        return SUITE_HORIZONS[suite]
    for base, value in SUITE_HORIZONS.items():
        if suite.startswith(f"{base}_"):
            return value
    raise _LiberoProtocolValueError(f"unsupported LIBERO suite {suite!r}")


def environment_version(benchmark: str) -> str:
    if benchmark == "libero":
        return f"libero-{LIBERO_REVISION}"
    if benchmark == "liberopro":
        return f"liberopro-{LIBEROPRO_REVISION}+assets-{LIBEROPRO_ASSET_REVISION}"
    raise _LiberoProtocolValueError(f"unsupported LIBERO benchmark {benchmark!r}")


def published_instruction(path: Path) -> str:
    """Read the Pro policy instruction from its published BDDL, not its filename."""

    text = path.read_text(encoding="utf-8")
    match = re.search(r"\(:language\s+(?:\"([^\"]+)\"|([^\)]+))\)", text, re.IGNORECASE)
    if not match:
        raise ValueError(f"LIBERO-Pro BDDL has no (:language ...) instruction: {path}")
    # LIBERO's PDDL scanner lowercases the source and joins language tokens.
    # Preserve that model input: pi0.5's tokenizer retains prompt case.
    return " ".join((match.group(1) or match.group(2) or "").lower().split())


def _asset_reference(relative: object, expected: object, *, label: str) -> tuple[str, str]:
    if not isinstance(relative, str) or not relative.strip() or relative != relative.strip():
        raise _LiberoProtocolValueError(
            f"LIBERO-Pro {label} asset path must be a canonical relative path"
        )
    candidate = Path(relative)
    if candidate.is_absolute() or not candidate.parts or ".." in candidate.parts:
        raise _LiberoProtocolValueError(f"LIBERO-Pro {label} asset path is unsafe")
    if not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None:
        raise _LiberoProtocolValueError(f"LIBERO-Pro {label} asset digest is invalid")
    return relative, expected


def validate_asset_metadata(metadata: Mapping[str, Any]) -> None:
    """Validate immutable Pro asset identities without reading the filesystem."""

    manifest_id = metadata.get("asset_manifest_id")
    if not isinstance(manifest_id, str) or re.fullmatch(r"[0-9a-f]{64}", manifest_id) is None:
        raise _LiberoProtocolValueError("LIBERO-Pro asset_manifest_id must be a SHA-256")
    _asset_reference(
        metadata.get("asset_bddl_path"),
        metadata.get("asset_bddl_sha256"),
        label="BDDL",
    )
    _asset_reference(
        metadata.get("asset_init_states_path"),
        metadata.get("asset_init_states_sha256"),
        label="initial-state",
    )

