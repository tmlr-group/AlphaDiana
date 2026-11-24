"""Prepare reproducible public/private datasets from Hub or local sources.

The default serialized format is Parquet. JSON and JSONL are available for
small datasets and debugging. General entry points live in flat ``prepare_*.py``
modules; benchmark-specific robotics preparers live under ``robotics/``.
"""

from pkgutil import extend_path

from importlib import import_module

__path__ = extend_path(__path__, __name__)

# Inventory-only adapters must not initialize unrelated prepared-dataset I/O.
# The public exports retain their original owners and identities.
_IO_EXPORTS = {
    "dataset_dir",
    "default_root",
    "open_dataset",
    "read_manifest",
    "read_prepared",
    "read_public_prepared",
    "read_records",
}

__all__ = [
    "MANIFEST_SCHEMA_VERSION",
    "ROW_SCHEMA_VERSION",
    "BuildRequest",
    "DatasetManifest",
    "ExistingPolicy",
    "NormalizeContext",
    "OutputFormat",
    "PreparedDataset",
    "PreparedExample",
    "canonical_json",
    "dataset_dir",
    "default_root",
    "open_dataset",
    "prepare_dataset",
    "raw_digest",
    "read_manifest",
    "read_prepared",
    "read_public_prepared",
    "read_records",
    "sha256_hex",
    "task_uid",
]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    owner = "io" if name in _IO_EXPORTS else "core"
    value = getattr(import_module(f"{__name__}.{owner}"), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
