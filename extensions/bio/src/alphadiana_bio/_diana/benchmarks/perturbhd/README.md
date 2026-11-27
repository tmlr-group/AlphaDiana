# PerturbHD benchmark adapter

The adapter exposes prepared PerturbHD tasks and connects candidate output to
the benchmark scorer.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | PerturbHD registration stays importable without optional scientific packages. |
| [`resume.py`](resume.py) | Verify retained PerturbHD identities before accepting a resumed run. |
| [`scorer.py`](scorer.py) | Continuous Recall scoring through canonical protected PerturbHD evaluation. |

## Domain contract and usage

- Load tasks only from an admitted Ready freeze, then bind protected Continuous Recall scoring.
- Keep retained identities stable during resume; lazy registration must not import the heavy runtime.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio benchmark providers](../README.md).
