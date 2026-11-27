# ZeroClaw runtime assets

The bridge and Dockerfiles define the interfaces and dependencies used to
launch ZeroClaw in a controller container.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`Dockerfile`](Dockerfile) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.controller`](Dockerfile.controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`zeroclaw_bridge.py`](zeroclaw_bridge.py) | Minimal OpenAI-compatible bridge for ZeroClaw CLI. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [ZeroClaw adapter](../README.md).
