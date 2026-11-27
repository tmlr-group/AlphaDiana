# PerturbHD preparation tests

Exercise artifact validation, reconstruction, evaluator manifests and
immutable source records using the local fixtures.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | The candidate index, public tasks, split manifest and task contract are versioned input records for preparation tests. |
| [`test_artifacts.py`](test_artifacts.py) | 13 test functions covering rank hits uses floor clamp and keeps boundary ties; display match is diagnostic and both metrics use unrounded tolerance. |
| [`test_contracts.py`](test_contracts.py) | 19 test functions covering contract reader rejects oversized input before json parsing; public contract is model independent and round trips to task package. |
| [`test_evaluator_image.py`](test_evaluator_image.py) | 12 test functions covering unavailable container runtime emits inconclusive image report; missing labels publish a sanitized inconclusive report. |
| [`test_freeze.py`](test_freeze.py) | 9 test functions covering freeze unit accepts complete evidence; freeze unit rejects a stale grading config binding. |
| [`test_reconstruct.py`](test_reconstruct.py) | 39 test functions covering source registry separates verified identity from license status; split generation scope contains only owned runner inputs. |
| [`test_reconstruction.py`](test_reconstruction.py) | 14 test functions covering missing raw evidence publishes inconclusive report and no unit; invalid gate a publishes failed report. |
| [`test_runtime.py`](test_runtime.py) | 7 test functions covering packaged dataset config requires a resolved freeze root; dataset config rejects unresolved sentinels. |
| [`test_split_generation.py`](test_split_generation.py) | 12 test functions covering owned runner publishes twelve receipt bound official splits; owned runner rejects modified runner bytes. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/bio/perturbhd` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Bio preparation tests](../README.md).
