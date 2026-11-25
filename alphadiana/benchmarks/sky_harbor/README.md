# Sky Harbor benchmark

The [benchmark and scorer](__init__.py) bind a single-file task to its original
Harbor test tree and local image. [podman.py](podman.py) owns the per-attempt
container and reads the original verifier reward.

The [command](__main__.py) prints the task tree digest. See the
[configuration guide](../../../docs/benchmarks/sky-harbor.md) for the task
binding and launch instructions.
