# Review workspace tests

Check source origins, persisted rubrics, review decisions and case regression
operations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_origin.py`](test_origin.py) | 3 test functions covering prepared source binding survives dataset expiry without gold leak; environment binding rejects changed or unsupported consumer before dispatch. |
| [`test_workspace.py`](test_workspace.py) | 21 test functions covering review freeze reopen without source or private projection; draft survives restart and conflicting writer is rejected. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/results/review` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Saved result tests](../README.md).
