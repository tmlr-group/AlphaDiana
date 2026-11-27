# Analysis dependency notices

License texts document the separately attributed Pertpy and TransferLearning
MMD code used by analysis.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`pertpy-LICENSE.txt`](pertpy-LICENSE.txt) | Text resource: pertpy LICENSE. |
| [`transferlearning-MMD-LICENSE.txt`](transferlearning-MMD-LICENSE.txt) | Text resource: transferlearning MMD LICENSE. |

## Domain contract and usage

- Retain the bundled Pertpy and TransferLearning MMD license texts with the analysis implementation.
- Changing a wrapper or README does not change the license or provenance of its bundled components.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio analysis](../README.md).
