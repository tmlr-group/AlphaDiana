"""Read prepared catalog authority and maintain legacy benchmark resource views."""

from importlib.resources import files
from pathlib import Path

PREPARED_CATALOGS = (
    "liberopro_task_catalog.jsonl",
    "robocasa365_target50.jsonl",
)
CATALOGS = (*PREPARED_CATALOGS, "libero_task_catalog.jsonl")


def catalog_bytes(name: str) -> bytes:
    """Read a catalog without importing optional preparation or simulator code."""
    if name not in CATALOGS:
        raise ValueError(f"Unknown prepared benchmark catalog: {name}")
    return (
        files("alphadiana")
        .joinpath("data_preprocess", "robotics", "snapshots", name)
        .read_bytes()
    )


def sync_legacy_views(directory: Path, *, check: bool = False) -> None:
    """Generate or check the two compatibility copies in an explicit directory.

    This maintains historical resource reads; benchmark evaluation always reads
    the prepared snapshots. No simulator assets or other snapshots are copied.
    """
    for name in PREPARED_CATALOGS:
        content = catalog_bytes(name)
        destination = directory / name
        if check:
            if destination.read_bytes() != content:
                raise ValueError(
                    f"Legacy benchmark catalog differs from authority: {name}"
                )
        else:
            destination.write_bytes(content)
