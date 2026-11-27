# Evaluation and dashboard provider

Follow the [dashboard guide](../../../docs/workspaces/dashboard.md) to launch the Core GUI
or find a completed run. This package implements the Diana side of that service.

- [`api.py`](api.py) defines the versioned provider and its public exports.
- [`service.py`](service.py) handles dashboard operations.
- [`job_manager.py`](job_manager.py) owns job persistence, cancellation and resume.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analysis_jobs.py`](analysis_jobs.py) | Persist dashboard analysis jobs and run the canonical analyzer in a subprocess. |
| [`api.py`](api.py) | Public evaluation dashboard provider; importing it starts no services or jobs. |
| [`data_loader.py`](data_loader.py) | Load evaluation results from JSONL files and YAML configs. |
| [`job_manager.py`](job_manager.py) | Background job manager for evaluation runs. |
| [`models.py`](models.py) | Pydantic response schemas for the dashboard API. |
| [`sandbox_manager.py`](sandbox_manager.py) | Manage ROCK sandboxes for OpenClaw deployment. |
| [`service.py`](service.py) | Evaluation dashboard operations independent of HTTP presentation. |

## Service and worker lifecycle

- Core GUI calls the versioned Diana provider; importing the provider starts no workers.
- `job_manager.py` owns job persistence, admission, cancellation, and resume. `analysis_jobs.py` owns bounded saved-analysis workers.
- Keep credentials as references, preserve job/output ownership, and reconcile uncertain process outcomes before another execution.

## Verification

Use [tests for this capability](../../../tests/unit/services/evaluation/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Service implementations](../README.md).
