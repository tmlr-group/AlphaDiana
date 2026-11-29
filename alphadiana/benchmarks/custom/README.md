# Custom benchmark records

The custom benchmark adapter loads local task records for evaluations that use
an application-supplied task set.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | Custom benchmark: define problems directly in YAML config. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
