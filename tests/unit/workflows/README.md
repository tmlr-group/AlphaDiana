# Workflow composition tests

Check campaign APIs, durable result commits, attempt authority, feedback and
single-rollout behavior.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_ale_feedback.py`](test_ale_feedback.py) | 15 test functions covering rounds share workspace and privately judge first best once; no candidate has no public or private eval. |
| [`test_ale_feedback_resume.py`](test_ale_feedback_resume.py) | 3 test functions covering resume only launches round five and audits the earliest tied best; rejects unverified prefix before solving. |
| [`test_attempt_authority.py`](test_attempt_authority.py) | 8 test functions covering dead owner with real effect refuses resume before setup; required admission write failure never dispatches or retries. |
| [`test_campaign_api.py`](test_campaign_api.py) | 4 test functions covering campaign orders filters and materializes exact commands; empty selection does not create output. |
| [`test_committed_result_failure.py`](test_committed_result_failure.py) | 5 test functions covering committed row survives mirror failure without replay; failure before jsonl commit is not reported as committed. |
| [`test_metric_persistence_boundary.py`](test_metric_persistence_boundary.py) | 1 test functions covering unpersistable metric does not lose primary score. |
| [`test_observational_metrics.py`](test_observational_metrics.py) | 2 test functions covering answer length records text shape without changing score; metric failure cannot mutate primary result. |
| [`test_rollout_campaign.py`](test_rollout_campaign.py) | 2 test functions covering generated campaign scripts preserve literal arguments; invalid campaign names and complex variable references. |
| [`test_run_ownership.py`](test_run_ownership.py) | 9 test functions covering live process refuses duplicate and resume preserves completed sample; independent runs and idempotent ownership. |
| [`test_single_rollout.py`](test_single_rollout.py) | 22 test functions covering select task requires one task without id; select task uses explicit id. |
| [`test_task_dispatcher.py`](test_task_dispatcher.py) | 2 test functions covering cancel during ordinary retry wait stops second attempt; cancel before queued callback prevents new attempt. |
| [`test_versioned_campaign.py`](test_versioned_campaign.py) | 30 test functions covering matrix planning counts samples without allocating; python yaml and frozen plan share identity. |
| [`test_workflow_observation.py`](test_workflow_observation.py) | 1 test functions covering new harness retry and resumption. |
| [`test_workflow_ownership.py`](test_workflow_ownership.py) | 7 test functions covering workflow module has one canonical owner; public workflows roundtrip and historical pickle boundary. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/workflows` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
