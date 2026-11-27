# Humanity's Last Exam benchmarks

- [benchmark.py](benchmark.py) loads `hle` tasks and keeps the answer and
  metadata for the configured scorer.
- [verified.py](verified.py) implements the `hle_verified` task loader and
  its answer-checking and judge policy. The original
  `alphadiana.benchmarks.hle_verified` import resolves to the same module.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | HLE (Humanity's Last Exam) benchmark loader. |
| [`verified.py`](verified.py) | HLE-Verified loader and protected hybrid scorer for AlphaDiana. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
