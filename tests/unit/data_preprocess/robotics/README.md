# Robotics preparation tests

Exercise task catalogs, normalized rows, snapshots and provenance for the
supported robotics datasets.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_generate_robocasa_snapshot.py`](test_generate_robocasa_snapshot.py) | Checks registry extraction never imports simulator; incomplete official task set is rejected. |
| [`test_prepare_libero.py`](test_prepare_libero.py) | Checks public module exposes only the preparation contract; packaged catalog has every official task once. |
| [`test_prepare_liberopro.py`](test_prepare_liberopro.py) | Checks asset preparation creates usable manifest and offline cache; asset preparation rejects modified published file. |
| [`test_prepare_robocasa.py`](test_prepare_robocasa.py) | Checks one row per task and reset owned instruction; diagnostic horizon extension preserves official catalog. |
| [`test_prepare_robodojo.py`](test_prepare_robodojo.py) | Checks explicit extension has distinct identity and preserves native panel; invalid extension fails before panel or build. |
| [`test_prepare_vlabench.py`](test_prepare_vlabench.py) | Checks preparation preserves all fifty config ordinals; registry is never executed. |
| [`test_public_protocols.py`](test_public_protocols.py) | Checks public preparation imports no inference or simulator; explicit source root does not fall back. |
| [`test_robodojo_fast10.py`](test_robodojo_fast10.py) | Checks fast decoding is the preregistered 50 10; case list is frozen official cases. |
| [`test_robodojo_memory.py`](test_robodojo_memory.py) | Checks memory cases are distinct and validate; changed comparison case rejected. |
| [`test_robodojo_official.py`](test_robodojo_official.py) | Checks complete catalog and every case validate; generalization transition restarts variant layouts only. |
| [`test_robodojo_panel.py`](test_robodojo_panel.py) | Checks freeze and verify all layout and support assets; changed source or asset rejected. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/robotics` in the qualified development environment.

Parent guide: [Data preparation tests](../README.md).
