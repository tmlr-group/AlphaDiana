# Bio agent providers

See [direct baselines](direct_bio/README.md), [GEARS](gears/README.md) and the [Pi extension](pi/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`direct_bio/`](direct_bio/README.md) | The direct agent and baseline readers convert prepared CellOracle, GEARS and prior outputs into candidate artifacts for scoring. |
| [`gears/`](gears/README.md) | Read the task settings for the GEARS harness and return candidate output through Diana's agent interface. |
| [`pi/`](pi/README.md) | Single-cell tool server is the Bio-owned Pi entry point. |

## Domain contract and usage

- Select direct saved-artifact methods, GEARS execution, or the Bio Pi MCP tool through explicit registration.
- Keep protected references out of agent inputs and native tool responses.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
