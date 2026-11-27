# Bio workflow inspection

[Inspect saved Bio evidence](workflow-bio-inspection.md) explains how to trace
workload-specific inputs, actions and outcomes in Diana.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`workflow-bio-inspection.md`](workflow-bio-inspection.md) | This increment extends #152 using two retained Bio provider exports. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../../README.md) and the [installation availability guide](../../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [Bio preparation and scoring tests](../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio extension guides](../README.md).
