# Pi service deployment

The Compose definition describes the Pi deployment services and their runtime
configuration.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`compose.pi.yaml`](compose.pi.yaml) | YAML configuration for compose.pi. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Pi adapter](../README.md).
