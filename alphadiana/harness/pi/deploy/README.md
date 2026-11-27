# Pi service deployment

The Compose definition describes the Pi deployment services and their runtime
configuration.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`compose.pi.yaml`](compose.pi.yaml) | Default Harbor Compose overlay selected by `harbor.py`; mounts the declared Node binary and Pi install and forwards proxy settings. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Pi adapter](../README.md).
