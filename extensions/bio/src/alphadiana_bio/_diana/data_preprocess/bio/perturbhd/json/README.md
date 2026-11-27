# PerturbHD artifact schemas

These generated JSON Schemas define candidate indexes, evaluator bindings, and
conformance reports. The preparation workflow produces populated artifacts;
these resources describe their valid structure.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`perturbhd_candidate_index.json`](perturbhd_candidate_index.json) | JSON Schema for PerturbHDCandidateIndex; describes valid records, not measured outcomes. |
| [`perturbhd_conformance_report.json`](perturbhd_conformance_report.json) | JSON Schema for PerturbHDConformanceReport; describes valid records, not measured outcomes. |
| [`perturbhd_evaluator_binding.json`](perturbhd_evaluator_binding.json) | JSON Schema for PerturbHDEvaluatorBinding; describes valid records, not measured outcomes. |
| [`perturbhd_evaluator_build_manifest.json`](perturbhd_evaluator_build_manifest.json) | JSON Schema for PerturbHDEvaluatorBuildManifest; describes valid records, not measured outcomes. |
| [`perturbhd_evaluator_image_report.json`](perturbhd_evaluator_image_report.json) | JSON Schema for PerturbHDEvaluatorImageReport; describes valid records, not measured outcomes. |
| [`perturbhd_freeze_decision.json`](perturbhd_freeze_decision.json) | JSON Schema for PerturbHDFreezeDecision; describes valid records, not measured outcomes. |
| [`perturbhd_freeze_manifest.json`](perturbhd_freeze_manifest.json) | JSON Schema for PerturbHDFreezeManifest; describes valid records, not measured outcomes. |
| [`perturbhd_reconstruction_report.json`](perturbhd_reconstruction_report.json) | JSON Schema for PerturbHDReconstructionReport; describes valid records, not measured outcomes. |
| [`perturbhd_scale_report.json`](perturbhd_scale_report.json) | JSON Schema for PerturbHDScaleReport; describes valid records, not measured outcomes. |
| [`perturbhd_source_registry.json`](perturbhd_source_registry.json) | JSON Schema for PerturbHDSourceRegistry; describes valid records, not measured outcomes. |
| [`perturbhd_source_verification_report.json`](perturbhd_source_verification_report.json) | JSON Schema for PerturbHDSourceVerificationReport; describes valid records, not measured outcomes. |
| [`perturbhd_split_build_report.json`](perturbhd_split_build_report.json) | JSON Schema for PerturbHDSplitBuildReport; describes valid records, not measured outcomes. |
| [`perturbhd_split_generation_receipt.json`](perturbhd_split_generation_receipt.json) | JSON Schema for PerturbHDSplitGenerationReceipt; describes valid records, not measured outcomes. |
| [`perturbhd_split_manifest.json`](perturbhd_split_manifest.json) | JSON Schema for PerturbHDSplitManifest; describes valid records, not measured outcomes. |
| [`perturbhd_task_binding.json`](perturbhd_task_binding.json) | JSON Schema for PerturbHDTaskBinding; describes valid records, not measured outcomes. |
| [`perturbhd_task_contract.json`](perturbhd_task_contract.json) | JSON Schema for PerturbHDTaskContract; describes valid records, not measured outcomes. |

## Domain contract and usage

- These are generated JSON Schemas for candidate indexes, receipts, evaluator bindings, and conformance reports.
- They describe artifact structure, not a completed evaluator build or measured conformance outcome.
- Use [the companion guide](../../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [PerturbHD data contracts and preparation](../README.md).
