# Saved review workspace

Follow the [review workspace example](../../../docs/workspaces/native-review-workspace.md)
to open saved run evidence or freeze a regression case.

- [`workspace.py`](workspace.py) implements rubric, decision and case operations.
- [`storage.py`](storage.py) owns shared SQLite transactions, schema and version checks.
- [`origin.py`](origin.py) and [`anchors.py`](anchors.py) resolve evidence to its source.
