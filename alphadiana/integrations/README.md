# System compatibility imports

The [Apollo harness](../harness/apollo/README.md) implements execution.
[Legacy Apollo imports](apollo/README.md) keep existing consumers and saved
Python objects readable.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`apollo/`](apollo/README.md) | The Apollo harness owns Diana's Apollo execution. |

## Application integration boundary

- Invoke Apollo through its documented optional public execution APIs. Diana owns benchmark task binding and evidence interpretation.
- Keep reusable runtime mechanisms in Core and application-specific solving policy in Apollo.
- Use the integration guide and the relevant tests before changing public import or retained-result contracts.

## Verification

Use [tests for this capability](../../tests/unit/integrations/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
