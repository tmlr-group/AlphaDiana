# Evaluation and dashboard provider

The public provider exports service and model types to Core. The
implementation owns submission, cancellation, analysis and sandbox worker
lifecycle, and reads run results for the dashboard.

- [`api.py`](api.py)
- [`job_manager.py`](job_manager.py)
- [`service.py`](service.py)
