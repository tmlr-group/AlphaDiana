# Saved review workspace

Follow the [review workspace example](../../../docs/workspaces/native-review-workspace.md)
to open saved run evidence or freeze a regression case.

- [`workspace.py`](workspace.py) implements rubric, decision and case operations.
- [`storage.py`](storage.py) owns shared SQLite transactions, schema and version checks.
- [`origin.py`](origin.py) and [`anchors.py`](anchors.py) resolve evidence to its source.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`anchors.py`](anchors.py) | One exact public-source text anchor contract for reviews and discussions. |
| [`contracts.py`](contracts.py) | Versioned rubrics and assessment validation for accepted human/judge reviews. |
| [`evidence.py`](evidence.py) | Bound source selections to retained result rows without changing their bytes. |
| [`origin.py`](origin.py) | Retain dataset/environment ownership when a saved task becomes a case. |
| [`storage.py`](storage.py) | Native workspace persistence, immutable revisions and mutation receipts. |
| [`workspace.py`](workspace.py) | Transactional local review authority, drafts, immutable cases and receipts. |

## Source-linked review storage

- Review cases and workspace objects bind immutable source evidence. Store changes through the canonical transaction and revision boundaries.
- Research and observation services share this storage authority. They do not create independent copies of source truth.

## Verification

Use [tests for this capability](../../../tests/unit/results/review/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Saved runs and evidence](../README.md).
