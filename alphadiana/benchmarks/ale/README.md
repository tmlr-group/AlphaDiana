# ALE-Bench

[ale_bench.py](ale_bench.py) registers the benchmark and scorer.
[Native evaluation](native/README.md) prepares the official Apple Silicon tools
and runs the trusted evaluator in a separate interpreter.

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

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
