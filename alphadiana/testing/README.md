# Test subjects in the installed package

[Native model fixture](native_model_fixture.py) supplies deterministic model
responses for local tests. The [Bio extension](../../extensions/bio/README.md)
owns the separate Bio fixture.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native_model_fixture.py`](native_model_fixture.py) | Deterministic OpenAI-compatible TEST server, never a model benchmark. |

## Fixture usage

- The native model fixture is a deterministic test server for exercising real harness transport and evidence paths.
- It does not represent a benchmark model. Keep generated markers and expected tool calls aligned with consumer tests.
- Launching the fixture opens a local service; use bounded test lifecycle and cleanup.

## Verification

Use [test ownership map](../../tests/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
