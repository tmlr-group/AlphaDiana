# Public Python API tests

Exercise composition, command delegation, rescore behavior and result
interfaces through Diana's supported entry points.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_api_pipeline_demo.py`](test_api_pipeline_demo.py) | Public DirectLLM composition through a local HTTP fixture, with retained evidence and table/figure exports. |
| [`test_command_api.py`](test_command_api.py) | Command-provider admission, runner teardown, runtime ownership, batch validation, secret-safe diagnostics, exact run selection, and EvoX helpers. |
| [`test_composable_api.py`](test_composable_api.py) | Custom-component execution, Python/YAML/CLI parity, detached configuration, artifact retention, rescoring, analysis exports, and credential redaction. |
| [`test_extensibility_audit.py`](test_extensibility_audit.py) | Custom benchmark, agent, scorer, and environment integration through the existing Runner lifecycle. |
| [`test_rescore_validity.py`](test_rescore_validity.py) | Rescore validity updates, preserved solver failures, and unchanged files after unsuccessful rescoring. |
| [`test_result_paths.py`](test_result_paths.py) | Result and sidecar names, Unicode task IDs, destination conflicts, symlink rejection, and validation before writes. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/api` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
