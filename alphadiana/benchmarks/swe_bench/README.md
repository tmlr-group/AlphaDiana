# SWE-bench evaluation

Build tasks from repository issues and score submitted patches using the
benchmark's execution protocol.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | SWE-bench benchmark loader (SWE-bench/SWE-bench_Verified). |
| [`scorer.py`](scorer.py) | SWE-bench scorer backed by the official swebench harness. |
| [`tasks.py`](tasks.py) | Project benchmark tasks into the instance schema consumed by official SWE-bench. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
