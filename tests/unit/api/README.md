# Public Python API tests

Exercise composition, command delegation, rescore behavior and result
interfaces through Diana's supported entry points.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_api_pipeline_demo.py`](test_api_pipeline_demo.py) | 1 test functions covering direct llm pipeline preserves evidence and exports. |
| [`test_command_api.py`](test_command_api.py) | 9 test functions covering command import does not load presentation or start workers; invalid config fails before creating runner or results. |
| [`test_composable_api.py`](test_composable_api.py) | 22 test functions covering workspace json credentials redacted before persistence; nonsecret workspace bytes preserved. |
| [`test_extensibility_audit.py`](test_extensibility_audit.py) | 1 test functions covering custom environment lifecycle. |
| [`test_rescore_validity.py`](test_rescore_validity.py) | 3 test functions covering rescore replaces scorer error and analyzer counts judgment; successful rescore retains solver failure. |
| [`test_result_paths.py`](test_result_paths.py) | 8 test functions covering logprob sidecar roundtrip preserves unicode separators; invalid result names are rejected before writing. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/api` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
