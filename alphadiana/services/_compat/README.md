# Compatibility entry points

Legacy import paths remain available to installed clients. Find the
implementation through the individual adapter's re-export.

The [Bio extension](../../../extensions/bio/README.md) owns the older Bio imports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`evaluation_service/`](evaluation_service/README.md) | Use the evaluation implementation for new code. |
| [`research/`](research/README.md) | The installed Core launcher uses `governance.py` for backup and restore. |

## Public imports and implementation ownership

- Published provider and compatibility imports remain supported for installed Core clients and saved objects.
- Follow each adapter to `services/evaluation/` or `services/research/` before changing behavior. Preserve object and registry identity.
- Service imports must remain free of worker startup; actual operations own admission and side effects.

## Verification

Use [tests for this capability](../../../tests/unit/services/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Service implementations](../README.md).
