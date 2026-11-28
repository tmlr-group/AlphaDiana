# ALE-Bench

This package owns the ALE-Bench implementation. [ale_bench.py](ale_bench.py)
registers the task loader and scorer; Docker/GCC is the default evaluation path.
[Native evaluation](native/README.md) prepares the official Apple Silicon tools
and runs the trusted evaluator in a separate interpreter.

The sibling [ale_native/](../ale_native/README.md) directory is a legacy
compatibility entry point that forwards to [native/](native/README.md). It does
not contain a second evaluator implementation.

The native profile hashes the benchmark and worker source files.
[ale_native.py](ale_native.py) preserves the benchmark's lazy imports without
changing those source bytes. The [legacy benchmark module](../ale_bench.py)
and [legacy native commands](../ale_native/README.md) resolve to the same
implementations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native/`](native/README.md) | `macos-python-ahc027-v1` evaluates complete Python contest submissions on Apple Silicon macOS. |
| [`_source_output.py`](_source_output.py) | Keep the hashed ALE benchmark bound to the shared source extractor. |
| [`ale_bench.py`](ale_bench.py) | Official ALE-Bench task loading and public/private code evaluation. |
| [`ale_native.py`](ale_native.py) | Keep the source-hashed benchmark's lazy imports working after the move. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
