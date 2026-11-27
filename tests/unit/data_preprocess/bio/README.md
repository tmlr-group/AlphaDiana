# Bio preparation tests

Check public evidence snapshots, knowledge-graph and task records, and the
PerturbHD preparation contract.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`perturbhd/`](perturbhd/README.md) | Exercise artifact validation, reconstruction, evaluator manifests and immutable source records using the local fixtures. |
| [`test_build_evidence_snapshot.py`](test_build_evidence_snapshot.py) | 10 test functions covering successful zero result acquisition is unsupported; empty capture cli preserves output files. |
| [`test_knowledge_graph.py`](test_knowledge_graph.py) | 16 test functions covering publisher formats preserve source evidence; bounded traversal filters unknowns and empty lookup. |
| [`test_prepare_drug_perturbation.py`](test_prepare_drug_perturbation.py) | 3 test functions covering preparation freezes public state evidence and separates truth; preparation refuses missing metadata and duplicate conditions. |
| [`test_prepare_gene_discovery.py`](test_prepare_gene_discovery.py) | 2 test functions covering state basal write preserves nullable strings in legacy encoding; candidates come from the inference axis not released predictions. |
| [`test_profile_cpa_adapter.py`](test_profile_cpa_adapter.py) | 3 test functions covering cpa adapter conforms to protocol and validates spec and provenance; cpa adapter rejects stale raw axis embedding when non eval gene changes. |
| [`test_profile_linear_baseline.py`](test_profile_linear_baseline.py) | 5 test functions covering pca embedding is train only deterministic and requires allowlist; bilateral formula matches closed form and exact train mean fallback. |
| [`test_profile_models_framework.py`](test_profile_models_framework.py) | 7 test functions covering profile model spec strict schema digest stability and roundtrip; train only loader refuses val test ids and digest tracks selection. |
| [`test_profile_preprocess.py`](test_profile_preprocess.py) | 9 test functions covering source registry pins all five datasets including norman; norman single gene split preserves doubles and is fixed seed deterministic. |
| [`test_profile_scgen_adapter.py`](test_profile_scgen_adapter.py) | 2 test functions covering scgen adapter conforms to protocol and imports lazily; packaged scgen norman spec persists d1 disposition. |
| [`test_state_mapping.py`](test_state_mapping.py) | 3 test functions covering packaged public mapping resolves and matches axes; public mapping refuses modified bytes and axis identity. |
| [`test_state_readout_precheck.py`](test_state_readout_precheck.py) | 36 test functions covering saved decision round trip and read only loading; missing files are inconclusive. |
| [`test_target_scoring.py`](test_target_scoring.py) | 2 test functions covering train only serialized mapping matches estimator; training targets must be finite and unique. |
| [`test_task_package.py`](test_task_package.py) | 14 test functions covering manifest is label free and digest is deterministic; manifest locks the complete schema v2 identity. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/bio` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Data preparation tests](../README.md).
