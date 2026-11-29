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

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
