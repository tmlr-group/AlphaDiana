# Observation service tests

Check durable stream indexing, visibility reconciliation, committed live prefixes,
checked pagination, and offline rebuilds.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_queue.py`](test_queue.py) | Checks 205 rows empty cursor pages and duplicate receipt never change source; unknown after acceptance reopens by query without republication. |
| [`test_run_index.py`](test_run_index.py) | Checks live committed tail receipt replay and more than 100 rows; offline rebuild and source change reject stale links and cursors. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services/observations` in the qualified development environment.

Parent guide: [Service behavior tests](../README.md).
