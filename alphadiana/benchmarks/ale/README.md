# ALE-Bench

[ale_bench.py](ale_bench.py) registers the benchmark and scorer.
[Native evaluation](native/README.md) prepares the official Apple Silicon tools
and runs the trusted evaluator in a separate interpreter.

The native profile hashes the benchmark and worker source files.
[ale_native.py](ale_native.py) preserves the benchmark's lazy imports without
changing those source bytes. The [legacy benchmark module](../ale_bench.py)
and [legacy native commands](../ale_native/README.md) resolve to the same
implementations.
