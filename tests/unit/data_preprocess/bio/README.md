# Bio preparation tests

Check public evidence snapshots, knowledge-graph and task records, and the
PerturbHD preparation contract.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`perturbhd/`](perturbhd/README.md) | Exercise artifact validation, reconstruction, evaluator manifests and immutable source records using the local fixtures. |
| [`test_build_evidence_snapshot.py`](test_build_evidence_snapshot.py) | Checks successful zero result acquisition is unsupported; empty capture cli preserves output files. |
| [`test_knowledge_graph.py`](test_knowledge_graph.py) | Checks publisher formats preserve source evidence; bounded traversal filters unknowns and empty lookup. |
| [`test_prepare_drug_perturbation.py`](test_prepare_drug_perturbation.py) | Checks preparation freezes public state evidence and separates truth; preparation refuses missing metadata and duplicate conditions. |
| [`test_prepare_gene_discovery.py`](test_prepare_gene_discovery.py) | Checks state basal write preserves nullable strings in legacy encoding; candidates come from the inference axis not released predictions; release files must match their pins; live output uses the bound gene axis. |
| [`test_profile_cpa_adapter.py`](test_profile_cpa_adapter.py) | Checks cpa adapter conforms to protocol and validates spec and provenance; cpa adapter rejects stale raw axis embedding when non eval gene changes. |
| [`test_profile_linear_baseline.py`](test_profile_linear_baseline.py) | Checks pca embedding is train only deterministic and requires allowlist; bilateral formula matches closed form and exact train mean fallback. |
| [`test_profile_models_framework.py`](test_profile_models_framework.py) | Checks profile model spec strict schema digest stability and roundtrip; train only loader refuses val test ids and digest tracks selection. |
| [`test_profile_preprocess.py`](test_profile_preprocess.py) | Checks source registry pins all five datasets including norman; norman single gene split preserves doubles and is fixed seed deterministic. |
| [`test_profile_scgen_adapter.py`](test_profile_scgen_adapter.py) | Checks scgen adapter conforms to protocol and imports lazily; packaged scgen norman spec persists d1 disposition. |
| [`test_state_mapping.py`](test_state_mapping.py) | Checks packaged public mapping resolves and matches axes; public mapping refuses modified bytes and axis identity; every binding has release pins keyed by checkpoint. |
| [`test_state_readout_precheck.py`](test_state_readout_precheck.py) | Checks saved decision round trip and read only loading; missing files are inconclusive. |
| [`test_target_scoring.py`](test_target_scoring.py) | Checks train only serialized mapping matches estimator; positional release columns match gene-name columns and must be in order; training targets must be finite and unique. |
| [`test_task_package.py`](test_task_package.py) | Checks manifest is label free and digest is deterministic; manifest locks the complete schema v2 identity. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/bio` in the qualified development environment.

Parent guide: [Data preparation tests](../README.md).
