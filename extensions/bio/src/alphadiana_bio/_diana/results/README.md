# Bio evidence

Start with the [Bio evidence readers](bio/README.md) for saved material and task observations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Read saved episodes and observations and materialize score evidence for downstream use. |

## Domain contract and usage

- The `bio/` child owns saved Bio evidence readers and explicit imports/materialization.
- Reopening saved evidence must not rerun the original model or native agent.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
