"""Versioned public dataset-builder catalog for interaction clients."""
from importlib import import_module

from alphadiana._extensions import extension_available

from .core import ExistingPolicy, OutputFormat
from .io import default_root

PREPARATION_API_VERSION = 1

_BUILDERS = {"math.prepare": "alphadiana.data_preprocess.math.prepare",
'prepare_aime': 'alphadiana.data_preprocess.prepare_aime',
 'prepare_custom_data': 'alphadiana.data_preprocess.prepare_custom_data',
 'prepare_deep_research': 'alphadiana.data_preprocess.research.deep_research_bench',
 'prepare_deep_research_datasets': 'alphadiana.data_preprocess.research.deep_research_datasets',
 'prepare_deep_search': 'alphadiana.data_preprocess.research.deep_search',
 'robotics.generate_libero_catalog': 'alphadiana.data_preprocess.robotics.generate_libero_catalog',
 'robotics.generate_robocasa_snapshot': 'alphadiana.data_preprocess.robotics.generate_robocasa_snapshot',
 'robotics.prepare_calvin': 'alphadiana.data_preprocess.robotics.prepare_calvin',
 'robotics.prepare_libero': 'alphadiana.data_preprocess.robotics.prepare_libero',
 'robotics.prepare_liberopro': 'alphadiana.data_preprocess.robotics.prepare_liberopro',
 'robotics.prepare_robocasa': 'alphadiana.data_preprocess.robotics.prepare_robocasa',
 'robotics.prepare_robodojo': 'alphadiana.data_preprocess.robotics.prepare_robodojo',
 'robotics.prepare_vlabench': 'alphadiana.data_preprocess.robotics.prepare_vlabench'}


def available_builders() -> tuple[str, ...]:
    robotics = extension_available("robotics")
    return tuple(name for name in _BUILDERS if robotics or not name.startswith("robotics."))


def get_builder(name: str):
    """Return one canonical builder's public operations and catalog constants."""
    if name not in _BUILDERS:
        raise ValueError(f"Unknown dataset builder: {name}")
    if name.startswith("robotics.") and not extension_available("robotics"):
        raise ValueError(f"Dataset builder '{name}' requires the alphadiana[robotics] extension")
    return import_module(_BUILDERS[name])
