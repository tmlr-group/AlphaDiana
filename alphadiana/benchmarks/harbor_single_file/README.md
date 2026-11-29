# Harbor single-file task adapter

The registered key `sky_harbor` selects a task-format adapter, not a standalone
benchmark suite. It requires an externally supplied task collection.

The [task loader and scorer](__init__.py) bind each single-file task to its
original Harbor test tree and local image. [podman.py](podman.py) owns the
per-attempt container and reads the original verifier reward.

The [command](__main__.py) prints the task tree digest. See the
[configuration guide](../../../docs/benchmarks/sky-harbor.md) for the task
binding and launch instructions.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`__init__.py`](__init__.py) | Register the task loader and scorer; validate task bindings and prepare public task inputs. |
| [`__main__.py`](__main__.py) | Command-line entry point for the Harbor task-tree digest. |
| [`podman.py`](podman.py) | Execute one SkyDiscover Harbor-format verdict in a fresh Podman container. |

Preparation, configuration, and runtime prerequisites: [adapter guide](../../../docs/benchmarks/sky-harbor.md).

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
