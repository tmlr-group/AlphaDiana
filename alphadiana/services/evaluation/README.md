# Evaluation and dashboard provider

Follow the [dashboard guide](../../../docs/workspaces/dashboard.md) to launch the Core GUI
or find a completed run. This package implements the Diana side of that service.

- [`api.py`](api.py) defines the versioned provider and its public exports.
- [`service.py`](service.py) handles dashboard operations.
- [`job_manager.py`](job_manager.py) owns job persistence, cancellation and resume.
