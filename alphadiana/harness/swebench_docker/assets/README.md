# Container launch assets

Shell launchers and the matching settings configure OpenClaw, OpenCode and
ZeroClaw in patch-task containers.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`openclaw.json`](openclaw.json) | OpenClaw provider, agent, tool, and gateway defaults copied into the patch-task container by `run_openclaw.sh`. |
| [`opencode.json.template`](opencode.json.template) | Runtime configuration template for opencode.json; the launcher supplies concrete values. |
| [`run_openclaw.sh`](run_openclaw.sh) | Shell entry point for run openclaw; inspect arguments and side effects before running. |
| [`run_opencode.sh`](run_opencode.sh) | Shell entry point for run opencode; inspect arguments and side effects before running. |
| [`run_zeroclaw.sh`](run_zeroclaw.sh) | Shell entry point for run zeroclaw; inspect arguments and side effects before running. |
| [`zeroclaw.toml.template`](zeroclaw.toml.template) | Runtime configuration template for zeroclaw.toml; the launcher supplies concrete values. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [SWE-bench Docker agent](../README.md).
