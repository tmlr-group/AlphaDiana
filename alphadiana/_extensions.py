"""Discover optional Diana companions without importing their implementations."""

from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

_COMPONENTS = {
    "bio": {
        "benchmark": {"gears_perturb", "perturbhd", "retrospective_perturbhd"},
        "agent": {"direct_bio", "gears", "apollo_bio_db_on"},
        "scorer": {"gears_perturb", "perturbhd", "retrospective_perturbhd"},
        "metric": {
            "profile_all_gene_pearson",
            "profile_delta_mean",
            "profile_delta_pearson",
            "profile_des",
            "profile_mae",
            "profile_pds",
        },
    },
    "robotics": {
        "benchmark": {"libero", "liberopro", "robocasa", "robodojo"},
        "agent": {
            "apollo_direct_vla",
            "apollo_robot_pi",
            "apollo_robotics",
            "apollo_robotics_replay",
            "direct_vla",
        },
        "scorer": {
            "apollo_direct_vla_episode",
            "apollo_robotics_episode",
            "apollo_robotics_replay_episode",
            "native_episode",
        },
    },
}


def extension_available(name: str) -> bool:
    """Return whether the companion's registration package is importable."""
    return find_spec(f"alphadiana_{name}") is not None


def extension_import_paths() -> list[str]:
    """Locate separate wheel payloads for the established Diana import names."""
    paths = []
    for name in _COMPONENTS:
        spec = find_spec(f"alphadiana_{name}")
        if spec is None:
            continue
        for directory in spec.submodule_search_locations or ():
            payload = Path(directory) / "_diana"
            if payload.is_dir():
                paths.append(str(payload))
    return paths


def missing_component(kind: str, key: object) -> str | None:
    """Give an installation route for a recognized unavailable component."""
    for name, components in _COMPONENTS.items():
        if isinstance(key, str) and key in components.get(kind.lower(), ()):
            if not extension_available(name):
                return f"{kind.capitalize()} '{key}' requires the alphadiana[{name}] extension"
    return None


def load_extension_components(group: str) -> None:
    """Load the selected registry family from each installed companion."""
    for name, components in _COMPONENTS.items():
        if group in components and extension_available(name):
            module = import_module(f"alphadiana_{name}.registration")
            getattr(module, f"load_{group}s")()
