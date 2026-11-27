# Robotics guides

[Robotics benchmarks](benchmarks/README.md) links to preparation, direct and
served executions, and the rules for interpreting episode evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmarks/`](benchmarks/README.md) | Start with the benchmark guide for prepared task catalogs, harnesses and episode scorers. |

## Companion packaging and entry points

- The `alphadiana-robotics` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../README.md) and the [installation availability guide](../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [robotics preparation tests](../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [AlphaDiana robotics extension](../README.md).
