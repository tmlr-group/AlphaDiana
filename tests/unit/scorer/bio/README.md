# Bio scoring tests

Check scoring configuration, bundle and image boundaries, candidate model
validation and metric calculation.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_config.py`](test_config.py) | Checks packaged config builds budget and digest pinned sandbox; sandbox build uses portable cpu quota when affinity is unavailable. |
| [`test_image_entrypoint.py`](test_image_entrypoint.py) | Checks image entrypoint returns only aggregate metrics; image entrypoint refuses incomplete ranking. |
| [`test_metric_validity.py`](test_metric_validity.py) | Checks cell mean validity check across all five synthetic datasets. |
| [`test_models_metrics.py`](test_models_metrics.py) | Checks evaluation key is the task package candidate key; submission requires exact index and reorders to frozen order. |
| [`test_profile_config.py`](test_profile_config.py) | Checks packaged profile config loads and reestimates limits; profile config digest is stable and sensitive to changes. |
| [`test_profile_leakage.py`](test_profile_leakage.py) | Checks entrypoint returns strict aggregates and baselines only; run profile aggregate rejects leaked per perturbation fields. |
| [`test_profile_metrics.py`](test_profile_metrics.py) | Checks delta pearson topk golden 3 to 5 genes; all gene pearson golden. |
| [`test_profile_models.py`](test_profile_models.py) | Checks gene axis digest matches state models convention; profile submission validates reorders and roundtrips. |
| [`test_sandbox_bundle.py`](test_sandbox_bundle.py) | Checks strict aggregate schema rejects label shaped output; podman command has no network mounts or writable root. |
| [`test_validator.py`](test_validator.py) | Checks production validator decodes full rows and uses podman. |
| [`test_protected_scoring.py`](test_protected_scoring.py) | Checks formal comparison uses one existing claim and never reopens test; saved state cannot bypass the upstream decision contract. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer/bio` in the qualified development environment.

Parent guide: [Scorer tests](../README.md).
