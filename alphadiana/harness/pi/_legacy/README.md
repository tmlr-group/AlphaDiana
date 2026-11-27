# Historical Pi Harbor imports

`alphadiana.harness.pi.harbor_adapter` and
`alphadiana.harness.pi.harbor_results` resolve to the
[current Pi Harbor implementation](../harbor.py).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`harbor_adapter.py`](harbor_adapter.py) | Published import path for the installed Pi agent used by Harbor. |
| [`harbor_results.py`](harbor_results.py) | Historical import path for the live Pi Harbor trial helpers. |

## Compatibility-only changes

- Published historical module names resolve to the current Pi Harbor owner. New behavior belongs in `../harbor.py`.
- Preserve object identity and serialized import lookup when changing these adapters. Avoid introducing a second implementation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Pi adapter](../README.md).
