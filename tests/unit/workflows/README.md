# Workflow composition tests

Check campaign APIs, durable result commits, attempt authority, feedback and
single-rollout behavior.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_ale_feedback.py`](test_ale_feedback.py) | Checks rounds share workspace and privately judge first best once; no candidate has no public or private eval. |
| [`test_ale_feedback_resume.py`](test_ale_feedback_resume.py) | Checks resume only launches round five and audits the earliest tied best; rejects unverified prefix before solving. |
| [`test_attempt_authority.py`](test_attempt_authority.py) | Checks dead owner with real effect refuses resume before setup; required admission write failure never dispatches or retries. |
| [`test_campaign_api.py`](test_campaign_api.py) | Checks campaign orders filters and materializes exact commands; empty selection does not create output. |
| [`test_committed_result_failure.py`](test_committed_result_failure.py) | Checks committed row survives mirror failure without replay; failure before jsonl commit is not reported as committed. |
| [`test_metric_persistence_boundary.py`](test_metric_persistence_boundary.py) | Checks unpersistable metric does not lose primary score. |
| [`test_observational_metrics.py`](test_observational_metrics.py) | Checks answer length records text shape without changing score; metric failure cannot mutate primary result. |
| [`test_rollout_campaign.py`](test_rollout_campaign.py) | Checks generated campaign scripts preserve literal arguments; invalid campaign names and complex variable references. |
| [`test_run_ownership.py`](test_run_ownership.py) | Exclusive run admission, lease retention through cleanup and drain, safe service redo, cancellation, and closed-runner behavior. |
| [`test_single_rollout.py`](test_single_rollout.py) | Fresh single-task execution, sample/run admission, persisted failures, and separation of candidate verdicts from evaluator or provider errors. |
| [`test_task_dispatcher.py`](test_task_dispatcher.py) | Checks cancel during ordinary retry wait stops second attempt; cancel before queued callback prevents new attempt. |
| [`test_versioned_campaign.py`](test_versioned_campaign.py) | Frozen campaign identities and populations, shared attempt/capacity limits, credential references, task drift, cancellation, and partial resume. |
| [`test_workflow_observation.py`](test_workflow_observation.py) | Checks new harness retry and resumption. |
| [`test_workflow_ownership.py`](test_workflow_ownership.py) | Canonical workflow and registry owners, public entry points, removed pickle boundaries, lazy imports, and relative output paths. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/workflows` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
