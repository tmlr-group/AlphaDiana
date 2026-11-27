# OpenClaw deployment inputs

Image recipes and runtime configurations define the controller and supported
gateway variants. The deployment helper builds or starts the configured
service.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deploy.py`](deploy.py) | Parse the selected OpenClaw deployment profile and prepare its runtime. |
| [`Dockerfile`](Dockerfile) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.controller`](Dockerfile.controller) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.fix-stream-timeout`](Dockerfile.fix-stream-timeout) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.patched`](Dockerfile.patched) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`Dockerfile.podman-stream-timeout`](Dockerfile.podman-stream-timeout) | Container build recipe; source pins and runtime dependencies are part of the environment identity. |
| [`openclaw.json`](openclaw.json) | JSON resource with `$schema`, `env`, `models`, `agents` fields. |
| [`openclaw_kimi.json`](openclaw_kimi.json) | JSON resource with `$schema`, `env`, `models`, `agents` fields. |
| [`openclaw_swe_bench.runtime.json`](openclaw_swe_bench.runtime.json) | JSON resource with `$schema`, `env`, `models`, `agents` fields. |
| [`patch_podman_openclaw_reasoning.js`](patch_podman_openclaw_reasoning.js) | Source for patch podman openclaw reasoning; invoked by the adjacent runtime or build recipe. |
| [`podman_gateway.yaml`](podman_gateway.yaml) | YAML configuration for podman gateway. |
| [`rock_agent_config.prebuilt.yaml`](rock_agent_config.prebuilt.yaml) | YAML configuration for rock agent config.prebuilt. |
| [`rock_agent_config.yaml`](rock_agent_config.yaml) | YAML configuration for rock agent config. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [OpenClaw adapter](../README.md).
