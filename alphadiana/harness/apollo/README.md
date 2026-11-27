# AlphaApollo harness

Use the `apollo` agent to evaluate a solver through AlphaApollo's versioned
public execution API. [Agent implementation](agent.py) owns setup, execution,
cancellation, cleanup and partial evidence. The response keeps the canonical
workflow result and trajectory for Diana's result store.

Start with the [Apollo harness guide](../../../docs/harnesses/apollo.md).
The [old import](../../integrations/apollo/adapter.py) still resolves to the
same agent implementation and preserves serialized Python names.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Optional Apollo subject adapter using its public single-problem execution API. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
