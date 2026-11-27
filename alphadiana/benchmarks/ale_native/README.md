# ALE-Bench native compatibility paths

The [ALE-Bench native profile](../ale/native/README.md) owns the code and
preparation instructions. This package preserves the published preparation
command, the isolated worker module and established Python imports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`prepare.py`](prepare.py) | Compatibility entry point for the ALE-Bench native prepare module. |
| [`worker.py`](worker.py) | Compatibility entry point for the ALE-Bench native worker module. |

## Using and changing this adapter

- This package preserves published command, worker, and import paths. The current implementation and native preparation procedure live in [ALE native](../ale/native/README.md).
- Preserve compatibility lookup and worker invocation when changing the current owner; do not duplicate evaluator logic here.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
