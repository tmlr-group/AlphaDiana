# ALE-Bench native compatibility paths

The [ALE-Bench native profile](../ale/native/README.md) owns the code and
preparation instructions. This package preserves the published preparation
command, the isolated worker module and established Python imports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`prepare.py`](prepare.py) | Compatibility entry point for the ALE-Bench native prepare module. |
| [`worker.py`](worker.py) | Compatibility entry point for the ALE-Bench native worker module. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
