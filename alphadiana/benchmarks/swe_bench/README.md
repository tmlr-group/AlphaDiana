# SWE-bench evaluation

Build tasks from repository issues and score submitted patches using the
benchmark's execution protocol.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | SWE-bench benchmark loader (SWE-bench/SWE-bench_Verified). |
| [`scorer.py`](scorer.py) | SWE-bench scorer backed by the official swebench harness. |
| [`tasks.py`](tasks.py) | Project benchmark tasks into the instance schema consumed by official SWE-bench. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
