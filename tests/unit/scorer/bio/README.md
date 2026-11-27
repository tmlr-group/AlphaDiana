# Bio scoring tests

Check scoring configuration, bundle and image boundaries, candidate model
validation and metric calculation.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_config.py`](test_config.py) | 3 test functions covering packaged config builds budget and digest pinned sandbox; sandbox build uses portable cpu quota when affinity is unavailable. |
| [`test_image_entrypoint.py`](test_image_entrypoint.py) | 3 test functions covering image entrypoint returns only aggregate metrics; image entrypoint refuses incomplete ranking. |
| [`test_metric_validity.py`](test_metric_validity.py) | 1 test functions covering cell mean validity check across all five synthetic datasets. |
| [`test_models_metrics.py`](test_models_metrics.py) | 11 test functions covering evaluation key is the task package candidate key; submission requires exact index and reorders to frozen order. |
| [`test_profile_config.py`](test_profile_config.py) | 5 test functions covering packaged profile config loads and reestimates limits; profile config digest is stable and sensitive to changes. |
| [`test_profile_leakage.py`](test_profile_leakage.py) | 12 test functions covering entrypoint returns strict aggregates and baselines only; run profile aggregate rejects leaked per perturbation fields. |
| [`test_profile_metrics.py`](test_profile_metrics.py) | 14 test functions covering delta pearson topk golden 3 to 5 genes; all gene pearson golden. |
| [`test_profile_models.py`](test_profile_models.py) | 7 test functions covering gene axis digest matches state models convention; profile submission validates reorders and roundtrips. |
| [`test_sandbox_bundle.py`](test_sandbox_bundle.py) | 9 test functions covering strict aggregate schema rejects label shaped output; podman command has no network mounts or writable root. |
| [`test_validator.py`](test_validator.py) | 1 test functions covering production validator decodes full rows and uses podman. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer/bio` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Scorer tests](../README.md).
