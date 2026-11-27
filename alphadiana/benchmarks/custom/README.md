# Custom benchmark records

The custom benchmark adapter loads local task records for evaluations that use
an application-supplied task set.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | Custom benchmark: define problems directly in YAML config. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
