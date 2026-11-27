# Bio scoring contracts

Models, metrics and validation define the scoring boundary. Bundle and image
entry points materialize and score candidate records in the configured
runtime.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio_perturb_hd.yaml`](bio_perturb_hd.yaml) | YAML configuration for bio perturb hd. |
| [`bio_profile_pred.yaml`](bio_profile_pred.yaml) | YAML configuration for bio profile pred. |
| [`bundle.py`](bundle.py) | Atomic Bio ranking comparisons evaluated behind one test-once claim. |
| [`config.py`](config.py) | Validated configuration for protected Bio ranking grading. |
| [`image_entrypoint.py`](image_entrypoint.py) | Fixed stdin/stdout entrypoint for one protected PerturbHD evaluator image. |
| [`ledger.py`](ledger.py) | Fail-closed budgets for Bio validation and final-test grading. |
| [`metrics.py`](metrics.py) | PerturbHD-compatible aggregate Bio ranking metrics. |
| [`models.py`](models.py) | Public, label-free contracts for Bio ranking graders. |
| [`profile_bundle.py`](profile_bundle.py) | Leak-resistant transport, budget, and test-once bundle for profile grading. |
| [`profile_config.py`](profile_config.py) | Validated configuration for protected Bio expression-profile prediction grading. |
| [`profile_entrypoint.py`](profile_entrypoint.py) | Fixed stdin/stdout entrypoint for one protected profile-prediction evaluator image. |
| [`profile_metrics.py`](profile_metrics.py) | Pure-function expression-profile prediction metrics for Bio evaluation. |
| [`profile_models.py`](profile_models.py) | Public, label-free submission contracts for Bio expression-profile grading. |
| [`profile_registry.py`](profile_registry.py) | MetricRegistry registrations for Bio expression-profile prediction metrics. |
| [`sandbox.py`](sandbox.py) | One-way, label-isolated execution of the protected Bio grader image. |
| [`validator.py`](validator.py) | Production bridge from proposal order to protected Bio ranking grading. |

## Domain contract and usage

- Ranking/profile submissions pass through metrics, budget ledgers, test-once claims, and digest-bound evaluators.
- Use the isolated Podman transport and explicit evaluator identities. Keep errors, missing submissions, and measured failures distinct.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio scoring](../README.md).
