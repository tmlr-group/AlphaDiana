# DeepSeek harness adapter

Run the DeepSeek harness and convert its rollout output into the common agent
or training capture contract.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | DeepSeek SDK in a disposable container or an explicitly owned host process. |
| [`training.py`](training.py) | DeepSeek wire fields at the shared native-token capture boundary. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
