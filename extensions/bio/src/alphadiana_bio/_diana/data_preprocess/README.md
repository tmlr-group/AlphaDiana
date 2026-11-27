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
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
