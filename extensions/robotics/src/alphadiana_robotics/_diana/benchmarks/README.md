# Robotics benchmark providers

The [robotics catalog](robotics/README.md) maps prepared task sources to execution and scoring.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robotics/`](robotics/README.md) | LIBERO, LIBERO-Pro, and RoboCasa registration in `benchmark.py`; RoboDojo registration and prepared-panel selection in `robodojo.py`. |

## Domain contract and usage

- The `robotics/` child owns prepared benchmark contracts and catalog interpretation.
- Registration stays lazy and must not import simulator or policy runtimes.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/benchmarks/test_robotics_catalog_authority.py).

Parent guide: [Diana namespace additions](../README.md).
