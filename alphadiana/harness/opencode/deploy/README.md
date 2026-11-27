# OpenCode controller images

The Docker and Podman controller recipes define how to build the runtime that
launches OpenCode tasks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`Containerfile.podman-controller`](Containerfile.podman-controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.controller`](Dockerfile.controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [OpenCode adapter](../README.md).
