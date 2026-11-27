# ZeroClaw runtime assets

The bridge and Dockerfiles define the interfaces and dependencies used to
launch ZeroClaw in a controller container.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`Dockerfile`](Dockerfile) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.controller`](Dockerfile.controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`zeroclaw_bridge.py`](zeroclaw_bridge.py) | Minimal OpenAI-compatible bridge for ZeroClaw CLI. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [ZeroClaw adapter](../README.md).
