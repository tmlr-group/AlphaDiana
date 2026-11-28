# Bio data preparation

Preparation commands build benchmark inputs and evidence records. The child
directories hold public mappings, state-model definitions and PerturbHD
artifacts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`json/`](json/README.md) | Generated JSON Schemas for precheck specifications and decisions; not populated outcomes. |
| [`perturbhd/`](perturbhd/README.md) | Source and split metadata, public artifact contracts, reconstruction and evaluator checks live here. |
| [`profile/`](profile/README.md) | Start at profile contracts for the prepared inputs and evaluator for the consumed output. |
| [`profile_models/`](profile_models/README.md) | This directory mirrors `../state_models/` for the `bio_profile_pred` track. |
| [`public_mappings/`](public_mappings/README.md) | Versioned mapping records carry the public identifiers used by the preparation code. |
| [`state_models/`](state_models/README.md) | This directory contains one reviewed model/runtime binding YAML per runnable STATE model. |
| [`state_release_pins/`](state_release_pins/README.md) | Reviewed SHA-256 pins for the published STATE release files read during Gene Discovery preparation. |
| [`build_evidence_snapshot.py`](build_evidence_snapshot.py) | Build a content-addressed evidence snapshot from public sources. |
| [`command_api.py`](command_api.py) | Lazy public Bio preparation operations for interaction clients. |
| [`prepare_drug_perturbation.py`](prepare_drug_perturbation.py) | Freeze a label-safe drug-perturbation reliability task from Tahoe outputs. |
| [`prepare_gene_discovery.py`](prepare_gene_discovery.py) | Prepare the real STATE-compatible PerturbHD gene-discovery demo inputs. |
| [`prepare_knowledge_graph.py`](prepare_knowledge_graph.py) | Prepare five published KG formats into a pinned, indexed public snapshot. |
| [`state_mapping.py`](state_mapping.py) | Versioned public STATE source, axis, split-membership, and release-file contracts. |
| [`state_readout_precheck.py`](state_readout_precheck.py) | Saved readout admission decisions; loading a decision never evaluates a model. |
| [`target_scoring.py`](target_scoring.py) | Frozen TRAIN-only linear mapping from STATE expression to one target phenotype. |
| [`task_package.py`](task_package.py) | Prepare frozen, label-free task contracts for Apollo-Bio discovery runs. |

## Domain contract and usage

- Capture public snapshots, package label-free tasks, and bind STATE readouts through the owning preparation modules.
- Gene/drug preparation and target mapping use declared sources; train-only target mapping must not read protected evaluation labels.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio dataset preparation](../README.md).
