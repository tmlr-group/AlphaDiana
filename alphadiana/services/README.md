# Service implementations

Evaluation owns Diana's job lifecycle, analysis workers and GUI provider.
Research routes workspace operations to their owners.
Observations owns stream collection, index queries and recovery through the shared
[workspace store](../results/review/README.md).
Core GUI calls the evaluation provider through the published `alphadiana.evaluation_service.api` path.
Compatibility modules forward published imports to their implementation.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_compat/`](_compat/README.md) | Legacy import paths remain available to installed clients. |
| [`evaluation/`](evaluation/README.md) | Follow the dashboard guide to launch the Core GUI or find a completed run. |
| [`observations/`](observations/README.md) | Implements stream collection, durable indexing, queries, and lifecycle recovery over the shared review store. |
| [`research/`](research/README.md) | Start with the research workspace guide to reach the workspace from Core GUI or Python. |

## Public imports and implementation ownership

- Published provider and compatibility imports remain supported for installed Core clients and saved objects.
- Follow each adapter to `services/evaluation/` or `services/research/` before changing behavior. Preserve object and registry identity.
- Service imports must remain free of worker startup; actual operations own admission and side effects.

## Verification

Use [tests for this capability](../../tests/unit/services/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
