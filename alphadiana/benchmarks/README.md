# Benchmark task contracts

Benchmark adapters load task sets and define execution and scoring contracts.
The registry selects a benchmark by name and the command API exposes catalog
operations.

- [`base.py`](base.py)
- [`registry.py`](registry.py)
- [`command_api.py`](command_api.py)
- [EvoX](evox/README.md) documents the prepared native and pinned SkyDiscover execution paths.

[Supported benchmark suites](../../docs/benchmarks/README.md) lists the original
configuration keys, scorers and input guides. Use [extensions](../../extensions/README.md)
to install the existing GEARS, PerturbHD and robotics suites.
