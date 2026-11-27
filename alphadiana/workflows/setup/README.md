# Evaluation composition

`components.py` explicitly loads built-in capabilities when requested. Each
registry lives with its capability (`benchmarks`, `harness`, `scorer`,
`measurement`, or `engine.sandbox`); capabilities do not import this composition
module to register themselves. Importing setup does not load optional runtimes.

`workflows.components` and `engine.components` are exact module aliases for
existing callers. Their class objects, registry state, registration keys remain shared. Historical pickle globals remain readable through these exports;
new registry reflection identifies the existing capability owner. Measurement contracts live in
`measurement.observations`; both older observations modules remain aliases.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`components.py`](components.py) | Explicit deferred built-in composition over capability-owned registries. |

## Explicit built-in composition

- `components.py` loads capability-owned registrations only when requested. Optional runtimes stay lazy until their profile is selected.
- Keep registries with their capabilities and preserve the shared object identities of published compatibility aliases.
- Validate a new component through its owner and the affected public import/composition contracts.

## Verification

Use [tests for this capability](../../../tests/unit/workflows/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Evaluation workflow composition](../README.md).
