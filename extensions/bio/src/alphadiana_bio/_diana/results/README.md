# Bio evidence

Start with the [Bio evidence readers](bio/README.md) for saved material and task observations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Read saved episodes and observations and materialize score evidence for downstream use. |

## Domain contract and usage

- The `bio/` child owns saved Bio evidence readers and explicit imports/materialization.
- Reopening saved evidence must not rerun the original model or native agent.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/results/README.md).

Parent guide: [Diana namespace additions](../README.md).
