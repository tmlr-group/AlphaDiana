# Published evaluation imports

- [`api.py`](api.py) exposes the provider loaded by Core GUI.
- [`models.py`](models.py) resolves historical dashboard model names.
- [`service.py`](service.py) keeps older endpoint validation scripts working.

Use the [evaluation implementation](../../evaluation/README.md) for new code.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`api.py`](api.py) | Versioned dashboard entry point for installed Core GUI releases. |
| [`models.py`](models.py) | Resolve the historical dashboard model names, including pickle lookups. |
| [`service.py`](service.py) | Keep the service import used by older endpoint validation scripts. |

## Public imports and implementation ownership

- Published provider and compatibility imports remain supported for installed Core clients and saved objects.
- Follow each adapter to `services/evaluation/` or `services/research/` before changing behavior. Preserve object and registry identity.
- Service imports must remain free of worker startup; actual operations own admission and side effects.

## Verification

Use [tests for this capability](../../../../tests/unit/services/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Compatibility entry points](../README.md).
