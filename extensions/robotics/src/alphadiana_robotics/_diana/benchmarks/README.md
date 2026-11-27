# Robotics benchmark providers

The [robotics catalog](robotics/README.md) maps prepared task sources to execution and scoring.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robotics/`](robotics/README.md) | `benchmark.py` registers `libero`, `liberopro`, `robocasa` and `robodojo`. |

## Domain contract and usage

- The `robotics/` child owns prepared benchmark contracts and catalog interpretation.
- Registration stays lazy and must not import simulator or policy runtimes.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
