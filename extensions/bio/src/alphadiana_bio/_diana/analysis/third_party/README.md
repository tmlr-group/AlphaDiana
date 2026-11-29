# Analysis dependency notices

License texts document the separately attributed Pertpy and TransferLearning
MMD code used by analysis.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`pertpy-LICENSE.txt`](pertpy-LICENSE.txt) | Retained license and attribution for the reused Pertpy analysis implementation. |
| [`transferlearning-MMD-LICENSE.txt`](transferlearning-MMD-LICENSE.txt) | Retained license and attribution for the reused MMD implementation. |

## Domain contract and usage

- Retain the bundled Pertpy and TransferLearning MMD license texts with the analysis implementation.
- Changing a wrapper or README does not change the license or provenance of its bundled components.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/analysis/README.md).

Parent guide: [Bio analysis](../README.md).
