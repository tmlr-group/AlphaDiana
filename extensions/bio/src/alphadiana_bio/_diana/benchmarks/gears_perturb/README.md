# GEARS perturbation benchmark

The benchmark adapter builds evaluation tasks from the configured data. Its
scorer reads candidate predictions and reports the contract's scores.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | Native AlphaDiana GEARS perturbation benchmark using an enhanced semantic contract. |
| [`scorer.py`](scorer.py) | Native GEARS perturbation scorer using an enhanced semantic contract. |

## Domain contract and usage

- The benchmark, scorer, and GEARS harness share the enhanced semantic contract.
- Keep task identity and runtime/semantic bindings aligned across all three owners.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio benchmark providers](../README.md).
