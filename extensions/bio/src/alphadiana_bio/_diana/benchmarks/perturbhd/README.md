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

- Load a bound task manifest. `constructed_fixture` tasks use the explicit fixture evaluator; `protected` tasks require an admitted Ready freeze and protected Continuous Recall scoring.
- Keep constructed and protected evaluator kinds in separate runs.
- Keep retained identities stable during resume; lazy registration must not import the heavy runtime.

## Verification

Use [the affected capability tests](../../../../../../../tests/integration/test_perturbhd_runner.py).

Parent guide: [Bio benchmark providers](../README.md).
