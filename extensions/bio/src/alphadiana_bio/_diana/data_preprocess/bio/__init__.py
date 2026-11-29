"""Public preparation contracts for Apollo-Bio benchmark tasks."""

from importlib import import_module

__all__ = [
    "CONTROL",
    "CandidateKey",
    "DATASET_ID",
    "DEFAULT_STATE_MODEL_BINDING",
    "DrugCandidate",
    "DrugPerturbationLabels",
    "DrugPerturbationTask",
    "GeneDiscoveryInputs",
    "PERTURBHD_REVISION",
    "PHENOTYPE",
    "PerturbHDCandidateIndex",
    "PerturbHDEvaluatorBinding",
    "PerturbHDSplitManifest",
    "PerturbHDTaskBinding",
    "PerturbHDTaskContract",
    "PreparedGeneDiscovery",
    "PreparedGeneDiscoveryInputs",
    "SNAPSHOT_PROVIDER",
    "SNAPSHOT_REVISION",
    "STATE_TAHOE_REVISION",
    "SnapshotRequest",
    "StateDrugEvidence",
    "StateCompatibilityReport",
    "TASK_PACKAGE_SCHEMA_VERSION",
    "TAHOE_METADATA_SOURCE",
    "TaskPackage",
    "build_snapshot",
    "check_state_compatibility",
    "load_gene_discovery_evidence",
    "prepare_gene_discovery_inputs",
    "validate_gene_discovery_binding",
    "validate_gene_discovery_dataset",
    "prepare_drug_perturbation_task",
    "resolve_task",
]

_EXPORTS = {
    "SNAPSHOT_PROVIDER": ".build_evidence_snapshot",
    "SNAPSHOT_REVISION": ".build_evidence_snapshot",
    "SnapshotRequest": ".build_evidence_snapshot",
    "build_snapshot": ".build_evidence_snapshot",
    "PerturbHDCandidateIndex": ".perturbhd",
    "PerturbHDEvaluatorBinding": ".perturbhd",
    "PerturbHDSplitManifest": ".perturbhd",
    "PerturbHDTaskBinding": ".perturbhd",
    "PerturbHDTaskContract": ".perturbhd",
    "resolve_task": ".perturbhd",
    "STATE_TAHOE_REVISION": ".prepare_drug_perturbation",
    "TAHOE_METADATA_SOURCE": ".prepare_drug_perturbation",
    "DrugCandidate": ".prepare_drug_perturbation",
    "DrugPerturbationLabels": ".prepare_drug_perturbation",
    "DrugPerturbationTask": ".prepare_drug_perturbation",
    "StateDrugEvidence": ".prepare_drug_perturbation",
    "prepare_drug_perturbation_task": ".prepare_drug_perturbation",
    "CONTROL": ".prepare_gene_discovery",
    "DATASET_ID": ".prepare_gene_discovery",
    "DEFAULT_STATE_MODEL_BINDING": ".prepare_gene_discovery",
    "PERTURBHD_REVISION": ".prepare_gene_discovery",
    "PHENOTYPE": ".prepare_gene_discovery",
    "GeneDiscoveryInputs": ".prepare_gene_discovery",
    "PreparedGeneDiscovery": ".prepare_gene_discovery",
    "PreparedGeneDiscoveryInputs": ".prepare_gene_discovery",
    "load_gene_discovery_evidence": ".prepare_gene_discovery",
    "prepare_gene_discovery_inputs": ".prepare_gene_discovery",
    "validate_gene_discovery_binding": ".prepare_gene_discovery",
    "validate_gene_discovery_dataset": ".prepare_gene_discovery",
    "TASK_PACKAGE_SCHEMA_VERSION": ".task_package",
    "CandidateKey": ".task_package",
    "StateCompatibilityReport": ".task_package",
    "TaskPackage": ".task_package",
    "check_state_compatibility": ".task_package",
}


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
