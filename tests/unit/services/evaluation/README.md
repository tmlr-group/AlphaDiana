# Evaluation service tests

Check job admission, retries, cancellation, worker drain, dashboard imports
and inspection.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_continuous_inspection.py`](test_continuous_inspection.py) | Checks continuous saved run is inspectable without binary rates; recorded zero duration remains zero. |
| [`test_deploy_admission.py`](test_deploy_admission.py) | Checks deployment persistence failure prevents external dispatch; owned deployment observes durable admission then real evaluation. |
| [`test_evaluation_service_aliases.py`](test_evaluation_service_aliases.py) | Checks service module is the canonical owner; versioned dashboard exports keep exact objects. |
| [`test_resume_admission.py`](test_resume_admission.py) | Checks resume log setup failure preserves original history request and logs; resume persist failure preserves old record before any dispatch. |
| [`test_service_ownership.py`](test_service_ownership.py) | Exclusive service history, durable job admission, cancellation, worker-start failures, drain ownership, recovered results, and secret-safe logs. |
| [`test_service_retry_policy.py`](test_service_retry_policy.py) | Checks invalid retry counts are rejected; existing default identity is unchanged and zero is distinct. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services/evaluation` in the qualified development environment.

Parent guide: [Service behavior tests](../README.md).
