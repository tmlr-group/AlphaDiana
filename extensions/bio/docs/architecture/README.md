# Bio evaluation contracts

[Bio evaluation boundaries](bio.md) describes the task, protected evaluator,
scoring and retained evidence contracts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio.md`](bio.md) | Curated KG import/query contracts are described in Bio knowledge graphs. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../../README.md) and the [installation availability guide](../../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [Bio preparation and scoring tests](../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio extension guides](../README.md).
