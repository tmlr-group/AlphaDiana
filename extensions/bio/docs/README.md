# Bio extension guides

Start at [Bio benchmark guides](benchmarks/README.md) to configure a run.
[Architecture](architecture/README.md) explains the contracts. [Workflows](workflows/README.md)
and [analysis](analysis/README.md) explain how to inspect saved evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analysis/`](analysis/README.md) | Native observations explains saved-run inspection. |
| [`architecture/`](architecture/README.md) | Bio evaluation boundaries describes the task, protected evaluator, scoring and retained evidence contracts. |
| [`benchmarks/`](benchmarks/README.md) | Bio benchmark guides |
| [`workflows/`](workflows/README.md) | Inspect saved Bio evidence explains how to trace workload-specific inputs, actions and outcomes in Diana. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../README.md) and the [installation availability guide](../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [Bio preparation and scoring tests](../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [AlphaDiana Bio extension](../README.md).
