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

Preparation, configuration, and runtime prerequisites: [benchmark guide](../../../docs/benchmarks/hle.md).

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
