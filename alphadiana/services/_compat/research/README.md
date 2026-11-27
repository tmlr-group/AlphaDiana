# Published research operation imports

The installed Core launcher uses [`governance.py`](governance.py) for backup and
restore. The existing Core workspace browser check loads `ResearchService`
through [`service.py`](service.py). Both forward to the
[research implementation](../../research/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`governance.py`](governance.py) | Workspace governance entry point for installed Core GUI launcher releases. |
| [`service.py`](service.py) | Keep the ResearchService import used by the Core workspace browser check. |

## Public imports and implementation ownership

- Published provider and compatibility imports remain supported for installed Core clients and saved objects.
- Follow each adapter to `services/evaluation/` or `services/research/` before changing behavior. Preserve object and registry identity.
- Service imports must remain free of worker startup; actual operations own admission and side effects.

## Verification

Use [tests for this capability](../../../../tests/unit/services/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Compatibility entry points](../README.md).
