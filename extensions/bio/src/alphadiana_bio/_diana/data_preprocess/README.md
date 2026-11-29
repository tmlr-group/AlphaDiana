# Bio dataset preparation

The [Bio preparation package](bio/README.md) owns the builders and their artifact contracts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Preparation commands build benchmark inputs and evidence records. |

## Domain contract and usage

- The `bio/` child owns source preparation and benchmark packaging.
- Preparation produces declared public inputs and evaluator bindings; it does not run a benchmark by itself.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Diana namespace additions](../README.md).
