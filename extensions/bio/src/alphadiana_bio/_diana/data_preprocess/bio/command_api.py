"""Lazy public Bio preparation operations for interaction clients."""

from importlib import import_module

BIO_COMMAND_API_VERSION = 1

_EXPORTS = {
    "build_snapshot_files": ("build_evidence_snapshot", "build_snapshot_files"),
    "EmptyCaptureUnsupported": ("build_evidence_snapshot", "EmptyCaptureUnsupported"),
    "run_official_archive_conformance": ("perturbhd.conformance", "run_official_archive_conformance"),
    "write_conformance_report": ("perturbhd.conformance", "write_conformance_report"),
    "build_evaluator_image": ("perturbhd.evaluator_image", "build_evaluator_image"),
    "freeze_perturbhd": ("perturbhd.freeze", "freeze_perturbhd"),
    "REPRESENTATIVE_UNIT": ("perturbhd.reconstruction", "REPRESENTATIVE_UNIT"),
    "run_all_unit_reconstruction": ("perturbhd.reconstruction", "run_all_unit_reconstruction"),
    "run_representative_reconstruction": ("perturbhd.reconstruction", "run_representative_reconstruction"),
    "acquire_source": ("perturbhd.source_and_splits", "acquire_source"),
    "build_artifact_split_manifests": ("perturbhd.source_and_splits", "build_artifact_split_manifests"),
    "build_imported_split_manifests": ("perturbhd.source_and_splits", "build_imported_split_manifests"),
    "verify_sources": ("perturbhd.source_and_splits", "verify_sources"),
    "write_json_atomic": ("perturbhd.source_and_splits", "write_json_atomic"),
    "generate_owned_split_manifests": ("perturbhd.split_generation", "generate_owned_split_manifests"),
}

__all__ = ["BIO_COMMAND_API_VERSION", *_EXPORTS]


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    module, member = _EXPORTS[name]
    return getattr(import_module(f"alphadiana.data_preprocess.bio.{module}"), member)
