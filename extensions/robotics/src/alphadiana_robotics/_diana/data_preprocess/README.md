# Robot dataset preparation

[Robotics preparation](robotics/README.md) owns builders, snapshots and preparation protocols.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robotics/`](robotics/README.md) | Dataset-specific commands produce the task catalogs and frozen snapshots used by robotics evaluation. |

## Domain contract and usage

- The `robotics/` child owns dataset-specific source preparation and catalog generation.
- Preserve pinned source provenance and generated catalog identities.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
