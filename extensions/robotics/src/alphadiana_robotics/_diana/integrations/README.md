# Apollo-facing extension modules

See [Apollo modules](apollo/README.md) for the extension's provider and compatibility paths.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`apollo/`](apollo/README.md) | Robotics agent and scorers consume Apollo episodes. |

## Domain contract and usage

- The `apollo/` child projects the supported Apollo native episode APIs into Diana evaluation.
- Apollo owns episode execution; Diana owns task binding, provenance, and independent outcome interpretation.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
