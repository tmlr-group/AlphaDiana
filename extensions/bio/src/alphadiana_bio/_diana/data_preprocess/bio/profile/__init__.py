"""Expression-profile prediction contracts, splits, baselines, and bindings.

Uses lazy submodule resolution so importing public contracts (such as
:class:`ProfileTaskPackage` or :class:`ProfileEvaluatorBinding`) loads data
models only and never triggers optional NumPy/SciPy scientific imports.
"""

from importlib import import_module

__all__ = [
    "CONTROL_TOKENS",
    "PROFILE_CELL_LINES",
    "PROFILE_DATASET_IDS",
    "PROFILE_DEFAULT_SEEDS",
    "PROFILE_EVALUATOR_CONTRACT_DIGEST",
    "PROFILE_SOURCE_BY_DATASET",
    "SCHEMA_VERSION",
    "CellMeanValidityReport",
    "DESStatus",
    "DESelectionMethod",
    "PodmanProfileValidator",
    "ProfileEvaluatorBinding",
    "ProfileSourceEntry",
    "ProfileSourcePolicy",
    "ProfileSourceRegistry",
    "ProfileSourceVerification",
    "ProfileSplitGenerationReceipt",
    "ProfileSplitGenerationUnit",
    "ProfileSplitManifest",
    "ProfileSplitMember",
    "ProfileTaskPackage",
    "build_baseline_submission",
    "build_profile_evaluator_image",
    "build_profile_final_evaluator",
    "build_profile_task_package",
    "build_profile_validation_evaluator",
    "build_protected_profile_bundle",
    "build_split_generation_receipt",
    "canonical_digest",
    "canonical_profile_grader_bundle_digest",
    "check_cell_mean_metric_validity",
    "classify_perturbation",
    "compute_cell_mean_predictions",
    "compute_train_mean_predictions",
    "extract_single_gene",
    "generate_single_gene_split",
    "load_profile_contract",
    "load_profile_source_registry",
    "profile_evaluator_contract_digest",
    "profile_unit_id",
    "render_profile_containerfile",
    "validate_protected_profile_bundle",
    "verify_profile_dataset_source",
]

_EXPORTS = {
    "CellMeanValidityReport": ".baselines",
    "build_baseline_submission": ".baselines",
    "check_cell_mean_metric_validity": ".baselines",
    "compute_cell_mean_predictions": ".baselines",
    "compute_train_mean_predictions": ".baselines",
    "DESelectionMethod": ".contracts",
    "DESStatus": ".contracts",
    "PROFILE_CELL_LINES": ".contracts",
    "PROFILE_DATASET_IDS": ".contracts",
    "PROFILE_DEFAULT_SEEDS": ".contracts",
    "PROFILE_EVALUATOR_CONTRACT_DIGEST": ".contracts",
    "PROFILE_SOURCE_BY_DATASET": ".contracts",
    "ProfileEvaluatorBinding": ".contracts",
    "ProfileSourceEntry": ".contracts",
    "ProfileSourcePolicy": ".contracts",
    "ProfileSourceRegistry": ".contracts",
    "ProfileSourceVerification": ".contracts",
    "ProfileSplitGenerationReceipt": ".contracts",
    "ProfileSplitGenerationUnit": ".contracts",
    "ProfileSplitManifest": ".contracts",
    "ProfileSplitMember": ".contracts",
    "ProfileTaskPackage": ".contracts",
    "SCHEMA_VERSION": ".contracts",
    "canonical_digest": ".contracts",
    "load_profile_contract": ".contracts",
    "load_profile_source_registry": ".contracts",
    "profile_evaluator_contract_digest": ".contracts",
    "profile_unit_id": ".contracts",
    "verify_profile_dataset_source": ".contracts",
    "PodmanProfileValidator": ".evaluator",
    "build_profile_final_evaluator": ".evaluator",
    "build_profile_validation_evaluator": ".evaluator",
    "build_profile_evaluator_image": ".evaluator_image",
    "build_protected_profile_bundle": ".evaluator_image",
    "canonical_profile_grader_bundle_digest": ".evaluator_image",
    "render_profile_containerfile": ".evaluator_image",
    "validate_protected_profile_bundle": ".evaluator_image",
    "CONTROL_TOKENS": ".contracts",
    "classify_perturbation": ".contracts",
    "extract_single_gene": ".contracts",
    "build_profile_task_package": ".splits",
    "build_split_generation_receipt": ".splits",
    "generate_single_gene_split": ".splits",
}


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
