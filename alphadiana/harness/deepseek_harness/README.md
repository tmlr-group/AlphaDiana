# DeepSeek harness adapter

Run the DeepSeek harness and convert its rollout output into the common agent
or training capture contract.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | DeepSeek SDK in a disposable container or an explicitly owned host process. |
| [`training.py`](training.py) | DeepSeek wire fields at the shared native-token capture boundary. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
