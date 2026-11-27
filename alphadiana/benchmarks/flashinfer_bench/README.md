# FlashInfer benchmark

These modules load kernel benchmark tasks, run candidate code in the
designated runtime and produce correctness and timing scores.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | One FlashInfer definition per Direct task; workloads remain verifier-private. |
| [`isolated_runner.py`](isolated_runner.py) | Allocator lifecycle adapter for Diana's pinned FlashInfer-Bench runner. |
| [`runtime.py`](runtime.py) | Narrow bridge to the pinned official evaluator (no local scoring surrogate). |
| [`scorer.py`](scorer.py) | Official FlashInfer scoring with explicit missing/ambiguous result accounting. |

Preparation, configuration, and runtime prerequisites: [benchmark guide](../../../docs/benchmarks/flashinfer-bench.md).

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
