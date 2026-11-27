# Robotics preparation tests

Exercise task catalogs, normalized rows, snapshots and provenance for the
supported robotics datasets.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_generate_robocasa_snapshot.py`](test_generate_robocasa_snapshot.py) | 6 test functions covering registry extraction never imports simulator; incomplete official task set is rejected. |
| [`test_prepare_libero.py`](test_prepare_libero.py) | 10 test functions covering public module exposes only the preparation contract; packaged catalog has every official task once. |
| [`test_prepare_liberopro.py`](test_prepare_liberopro.py) | 21 test functions covering asset preparation creates usable manifest and offline cache; asset preparation rejects modified published file. |
| [`test_prepare_robocasa.py`](test_prepare_robocasa.py) | 10 test functions covering one row per task and reset owned instruction; diagnostic horizon extension preserves official catalog. |
| [`test_prepare_robodojo.py`](test_prepare_robodojo.py) | 4 test functions covering explicit extension has distinct identity and preserves native panel; invalid extension fails before panel or build. |
| [`test_prepare_vlabench.py`](test_prepare_vlabench.py) | 3 test functions covering preparation preserves all fifty config ordinals; registry is never executed. |
| [`test_public_protocols.py`](test_public_protocols.py) | 3 test functions covering public preparation imports no inference or simulator; explicit source root does not fall back. |
| [`test_robodojo_fast10.py`](test_robodojo_fast10.py) | 17 test functions covering fast decoding is the preregistered 50 10; case list is frozen official cases. |
| [`test_robodojo_memory.py`](test_robodojo_memory.py) | 2 test functions covering memory cases are distinct and validate; changed comparison case rejected. |
| [`test_robodojo_official.py`](test_robodojo_official.py) | 4 test functions covering complete catalog and every case validate; generalization transition restarts variant layouts only. |
| [`test_robodojo_panel.py`](test_robodojo_panel.py) | 3 test functions covering freeze and verify all layout and support assets; changed source or asset rejected. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/robotics` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Data preparation tests](../README.md).
