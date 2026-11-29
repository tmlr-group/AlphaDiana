"""Read canonical prepared robotics benchmark catalogs."""

from importlib.resources import files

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
        files("alphadiana.data_preprocess.robotics").joinpath("snapshots", name)
        .read_bytes()
    )
