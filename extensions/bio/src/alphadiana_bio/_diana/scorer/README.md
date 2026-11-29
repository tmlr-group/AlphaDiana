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

## Verification

Use [the affected capability tests](../../../../../../tests/unit/scorer/bio/README.md).

Parent guide: [Diana namespace additions](../README.md).
