# Bio scoring

See [Bio scoring](bio/README.md) for protocol and score result ownership.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Models, metrics and validation define the scoring boundary. |

## Domain contract and usage

- The `bio/` child owns protected scoring and metric contracts.
- Keep private evaluator inputs with scoring rather than public task construction or agent execution.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
