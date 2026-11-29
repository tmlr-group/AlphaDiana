# Bio agent providers

See [direct baselines](direct_bio/README.md), [GEARS](gears/README.md) and the [Pi extension](pi/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`direct_bio/`](direct_bio/README.md) | The direct agent and baseline readers convert prepared CellOracle, GEARS and prior outputs into candidate artifacts for scoring. |
| [`gears/`](gears/README.md) | Read the task settings for the GEARS harness and return candidate output through Diana's agent interface. |
| [`pi/`](pi/README.md) | Single-cell tool server is the Bio-owned Pi entry point. |
| [`apollo_bio_db_on/`](apollo_bio_db_on/README.md) | Invoke Apollo's owned DB-on runtime and retain full prediction seals or explicitly incomplete startup evidence. |

## Domain contract and usage

- Select direct saved-artifact methods, GEARS execution, or the Bio Pi MCP tool through explicit registration.
- Keep protected references out of agent inputs and native tool responses.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/harness/README.md).

Parent guide: [Diana namespace additions](../README.md).
