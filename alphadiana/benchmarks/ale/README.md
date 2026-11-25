# ALE-Bench

Use [ale_bench.py](ale_bench.py) for the registered benchmark and scorer.
The [native profile](ale_native/README.md) prepares and admits the official
Apple Silicon tools and runs a trusted evaluator in a separate interpreter.

The native profile hashes the benchmark and worker source files. Their filenames
and relative paths within this suite keep the admitted sources byte-identical.
The [legacy module](../ale_bench.py) and [native entry points](../ale_native/README.md)
resolve to these implementations.
