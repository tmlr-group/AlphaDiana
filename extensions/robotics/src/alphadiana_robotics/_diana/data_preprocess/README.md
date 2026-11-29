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

## Verification

Use [the affected capability tests](../../../../../../tests/unit/data_preprocess/robotics/README.md).

Parent guide: [Diana namespace additions](../README.md).
