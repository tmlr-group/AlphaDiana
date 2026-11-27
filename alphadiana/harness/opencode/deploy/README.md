# OpenCode controller images

The Docker and Podman controller recipes define how to build the runtime that
launches OpenCode tasks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`Containerfile.podman-controller`](Containerfile.podman-controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.controller`](Dockerfile.controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [OpenCode adapter](../README.md).
