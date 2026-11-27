# LIBERO preparation internals

Read catalog data from the source checkout and convert it into task rows with
provenance for the parent entry point.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`catalog.py`](catalog.py) | Verified task catalogs for harness-backed LIBERO benchmarks. |
| [`checkout.py`](checkout.py) | Isolated access to the benchmark API in the pinned LIBERO checkout. |
| [`provenance.py`](provenance.py) | Pinned official LIBERO source discovery and provenance checks. |
| [`rows.py`](rows.py) | Canonical task-row construction for official LIBERO. |

## Domain contract and usage

- This is the private implementation for pinned checkout access, source verification, catalog validation, and row construction.
- The public entry remains `alphadiana.data_preprocess.robotics.prepare_libero`.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics data preparation](../README.md).
