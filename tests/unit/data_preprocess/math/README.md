# Math preparation tests

Check task catalogs and qualification against the small AlgoTune and Horizon
Math inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | These miniature AlgoTune and Horizon Math directories reproduce the input layouts used by catalog tests. |
| [`test_ale_catalog.py`](test_ale_catalog.py) | Checks load tasks preserves official statement verbatim; load tasks rejects duplicate catalog ids. |
| [`test_algotune_catalog.py`](test_algotune_catalog.py) | Checks load tasks projects official layout without importing task modules; load tasks rejects an incomplete official task. |
| [`test_horizon_catalog.py`](test_horizon_catalog.py) | Checks load tasks projects only public catalog fields; load tasks rejects duplicate problem ids. |
| [`test_horizon_qualification.py`](test_horizon_qualification.py) | Checks qualification exactly covers the audited index; manifest is audit metadata not a copy of private evaluation data. |
| [`test_task.py`](test_task.py) | Checks task owns an immutable snapshot of nested metadata; metadata record preserves json shape without mutating task. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess/math` in the qualified development environment.

Parent guide: [Data preparation tests](../README.md).
