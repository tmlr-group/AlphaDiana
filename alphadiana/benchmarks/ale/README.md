# ALE-Bench

This package owns the ALE-Bench implementation. [ale_bench.py](ale_bench.py)
registers the task loader and scorer; Docker/GCC is the default evaluation path.
[Native evaluation](native/README.md) prepares the official Apple Silicon tools
and runs the trusted evaluator in a separate interpreter.

The sibling [ale_native/](../ale_native/README.md) directory is a legacy
compatibility entry point that forwards to [native/](native/README.md). It does
not contain a second evaluator implementation.

The native profile hashes the benchmark and worker source files. Internal
imports and worker dispatch use their canonical owners. Re-admit native tasks
after updating Diana source; the existing digest checks reject stale tasks.
Source extraction is shared with other adapters through
[the common extractor](../_source_output.py).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native/`](native/README.md) | `macos-python-ahc027-v1` evaluates complete Python contest submissions on Apple Silicon macOS. |
| [`ale_bench.py`](ale_bench.py) | Official ALE-Bench task loading and public/private code evaluation. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
