# Prepared Bio profiles

Start at [profile contracts](contracts.py) for the prepared inputs and [evaluator](evaluator.py) for the consumed output.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`baselines.py`](baselines.py) | Cell-mean and train-mean baselines plus metric validity regression checks. |
| [`contracts.py`](contracts.py) | Versioned public and trusted contracts for Bio expression-profile prediction. |
| [`evaluator.py`](evaluator.py) | Bind a frozen ProfileTaskPackage to the protected profile evaluator. |
| [`evaluator_image.py`](evaluator_image.py) | Build protected profile-prediction evaluator bundles and OCI Containerfiles. |
| [`linear_baseline.py`](linear_baseline.py) | Train-only PCA gene embedding and Ahlmann-Eltze et al. (2025) bilateral linear baseline. |
| [`source_registry_v1.json`](source_registry_v1.json) | JSON resource with `entries`, `schema_version` fields. |
| [`splits.py`](splits.py) | Fixed-seed single-gene split generation and task package construction. |

## Domain contract and usage

- Public/trusted contracts, fixed-seed splits, source verification, and baseline builders define the profile preparation flow.
- `source_registry_v1.json` is a populated source registry; protected evaluator builders remain separate from public task data.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio data preparation](../README.md).
