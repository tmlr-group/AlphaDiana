# Review workspace tests

Check source origins, persisted rubrics, review decisions and case regression
operations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_origin.py`](test_origin.py) | Checks prepared source binding survives dataset expiry without gold leak; environment binding rejects changed or unsupported consumer before dispatch. |
| [`test_workspace.py`](test_workspace.py) | Checks review freeze reopen without source or private projection; draft survives restart and conflicting writer is rejected. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/results/review` in the qualified development environment.

Parent guide: [Saved result tests](../README.md).
