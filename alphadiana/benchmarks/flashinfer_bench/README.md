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

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
