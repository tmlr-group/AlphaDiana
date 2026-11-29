# SWE-bench Docker agent

[`agent.py`](agent.py) registers `swebench_docker`. It runs the configured
executor in a SWE-bench task container and returns its patch or output.
[`assets/`](assets/) holds the packaged launchers and settings.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`assets/`](assets/README.md) | Shell launchers and the matching settings configure OpenClaw, OpenCode and ZeroClaw in patch-task containers. |
| [`agent.py`](agent.py) | SWE-bench Docker agent. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
