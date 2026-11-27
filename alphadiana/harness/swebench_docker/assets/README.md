# Container launch assets

Shell launchers and the matching settings configure OpenClaw, OpenCode and
ZeroClaw in patch-task containers.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`openclaw.json`](openclaw.json) | JSON resource with `$schema`, `env`, `models`, `agents` fields. |
| [`opencode.json.template`](opencode.json.template) | Runtime configuration template for opencode.json; the launcher supplies concrete values. |
| [`run_openclaw.sh`](run_openclaw.sh) | Shell entry point for run openclaw; inspect arguments and side effects before running. |
| [`run_opencode.sh`](run_opencode.sh) | Shell entry point for run opencode; inspect arguments and side effects before running. |
| [`run_zeroclaw.sh`](run_zeroclaw.sh) | Shell entry point for run zeroclaw; inspect arguments and side effects before running. |
| [`zeroclaw.toml.template`](zeroclaw.toml.template) | Runtime configuration template for zeroclaw.toml; the launcher supplies concrete values. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [SWE-bench Docker agent](../README.md).
