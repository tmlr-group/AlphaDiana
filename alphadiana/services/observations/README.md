# Workspace observations

Implements stream collection, durable indexing, queries, and lifecycle recovery
over the shared [review store](../../results/review/README.md). See the
[observation index](../../../docs/workspaces/native-observation-index.md) and
[observation lifecycle](../../../docs/workspaces/native-observation-lifecycle.md)
guides.

- [`queue.py`](queue.py) owns durable bounded collection and publication of committed observation sources.
- [`lifecycle.py`](lifecycle.py) implements stream resume, flush, purge, and retention checks.
- [`run_index.py`](run_index.py) owns receipt-backed, rebuildable indexes over committed native JSONL runs.
- [`sources.py`](sources.py) validates observation sources and projects bounded public records.
- [`store.py`](store.py) stores queryable observation projections inside the native workspace snapshot.

## Index and lifecycle authority

- Committed run records remain authoritative. Observation indexes are bounded, receipt-backed projections that can be rebuilt.
- Use `queue.py` for collection and `lifecycle.py` for resume, flush, purge, and retention checks.
- Preserve source watermarks and atomic checkpoints when changing indexing behavior.

## Verification

Use [tests for this capability](../../../tests/unit/services/observations/README.md) to select affected tests.

Parent guide: [Service implementations](../README.md).
