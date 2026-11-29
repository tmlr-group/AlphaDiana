# ALE-Bench native compatibility paths

This directory contains compatibility entry points, not a second ALE-Bench
implementation. The [canonical native package](../ale/native/README.md) owns
the evaluator and preparation code under `ale/native/`.

Published legacy imports and module commands forward to the canonical package.
The internal [execution profile](../ale/native/profile.py) launches
`alphadiana.benchmarks.ale.native.worker` directly.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`__init__.py`](__init__.py) | Re-export the canonical profile and alias the official, process and profile modules. |
| [`prepare.py`](prepare.py) | Forward imports and module execution to ale.native.prepare. |
| [`worker.py`](worker.py) | Forward imports and isolated worker execution to ale.native.worker. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
