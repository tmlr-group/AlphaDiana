# Research workspace operations

Start with the [research workspace guide](../../../docs/workspaces/native-research-workspace.md)
to reach the workspace from Core GUI or Python.

- [`service.py`](service.py) dispatches research workspace operations.
- [`schedulers.py`](schedulers.py) owns opt-in polling and shutdown for alerts,
  exports, evaluations and observations.
- [`export_schedules.py`](export_schedules.py) stores export schedules and
  advances due exports when the scheduler ticks.
- [`governance.py`](governance.py) owns backup and restore.
- [Review storage](../../results/review/README.md) owns shared SQLite persistence.
- [Workspace skills](skills/README.md) provide help for the product assistant.
