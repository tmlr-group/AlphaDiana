# Training capture contract

Public record types, capture production, endpoint handling and legacy batch
conversion form the evidence boundary used by training consumers.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`endpoint.py`](endpoint.py) | Owned bounded HTTP/SSE transport for a native capture episode. |
| [`legacy_batches.py`](legacy_batches.py) | Legacy scored-group collection and batch projection; scoring remains caller-owned. |
| [`producer.py`](producer.py) | Native token attribution and complete-episode capture from observed serving responses. |
| [`records.py`](records.py) | Native capture identities, wire records and request validation; no transport or trainer. |

## Capture is evidence

- Capture records model, request, policy, sampling, and token observations from the actual native runtime.
- Preserve versioned reader compatibility and retain unknown or missing fields honestly. Raw capture alone is not a benchmark score.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
