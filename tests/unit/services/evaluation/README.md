# Evaluation service tests

Check job admission, retries, cancellation, worker drain, dashboard imports
and inspection.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_continuous_inspection.py`](test_continuous_inspection.py) | 3 test functions covering continuous saved run is inspectable without binary rates; recorded zero duration remains zero. |
| [`test_deploy_admission.py`](test_deploy_admission.py) | 7 test functions covering deployment persistence failure prevents external dispatch; owned deployment observes durable admission then real evaluation. |
| [`test_evaluation_service_aliases.py`](test_evaluation_service_aliases.py) | 8 test functions covering service module is the canonical owner; versioned dashboard exports keep exact objects. |
| [`test_resume_admission.py`](test_resume_admission.py) | 7 test functions covering resume log setup failure preserves original history request and logs; resume persist failure preserves old record before any dispatch. |
| [`test_service_ownership.py`](test_service_ownership.py) | 12 test functions covering failed admission never dispatches or retains in memory request; corrupt history is preserved and failed constructor releases owner. |
| [`test_service_retry_policy.py`](test_service_retry_policy.py) | 4 test functions covering invalid retry counts are rejected; existing default identity is unchanged and zero is distinct. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services/evaluation` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Service behavior tests](../README.md).
