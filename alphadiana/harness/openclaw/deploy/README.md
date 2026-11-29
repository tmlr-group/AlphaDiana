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
| [`openclaw.json`](openclaw.json) | Default gateway model, agent, tool, and provider settings consumed by the deployment recipes. |
| [`openclaw_kimi.json`](openclaw_kimi.json) | Kimi-specific gateway settings; retains its own prompt-cache and model configuration. |
| [`openclaw_swe_bench.runtime.json`](openclaw_swe_bench.runtime.json) | SWE-bench gateway profile with task-container workspace and tool settings. |
| [`patch_podman_openclaw_reasoning.js`](patch_podman_openclaw_reasoning.js) | Patch the pinned OpenClaw reply and gateway bundles to forward reasoning and stream settings. |
| [`podman_gateway.yaml`](podman_gateway.yaml) | YAML configuration for podman gateway. |
| [`rock_agent_config.prebuilt.yaml`](rock_agent_config.prebuilt.yaml) | YAML configuration for rock agent config.prebuilt. |
| [`rock_agent_config.yaml`](rock_agent_config.yaml) | YAML configuration for rock agent config. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [OpenClaw adapter](../README.md).
