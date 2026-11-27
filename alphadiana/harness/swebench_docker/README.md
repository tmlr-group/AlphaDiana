# SWE-bench Docker agent

[`agent.py`](agent.py) registers `swebench_docker`. It runs the configured
executor in a SWE-bench task container and returns its patch or output.
[`assets/`](assets/) holds the packaged launchers and settings.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`assets/`](assets/README.md) | Shell launchers and the matching settings configure OpenClaw, OpenCode and ZeroClaw in patch-task containers. |
| [`agent.py`](agent.py) | SWE-bench Docker agent. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
