# Robotics environment and policy harnesses

Start with the [Direct VLA agent](direct_vla/README.md) for the native-policy execution boundary.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`direct_vla/`](direct_vla/README.md) | Coordinate vision-language-action inference through the native worker and attach runtime provenance to the returned robotics evidence. |

## Domain contract and usage

- The `direct_vla/` child owns direct native simulator/policy execution.
- Keep public task inputs, policy runtime, and retained episode outcomes under the existing lifecycle.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
