# GEARS adapter

Read the task settings for the GEARS harness and return candidate output
through Diana's agent interface.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Native AlphaDiana GEARS agent using an enhanced semantic contract. |

## Domain contract and usage

- The native GEARS adapter shares its semantic binding with the benchmark and scorer.
- Prepare declared data/model inputs before execution and preserve those identities with the result.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio agent providers](../README.md).
