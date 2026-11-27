# SWE-bench Docker compatibility

The historical `alphadiana.harness.container_patch.agent` module resolves to
the [SWE-bench Docker agent](../swebench_docker/agent.py).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Historical module path for the SWE-bench Docker agent. |

## Historical import compatibility

- `agent.py` preserves the historical module path and resolves to the current SWE-bench Docker implementation.
- Change execution behavior in `harness/swebench_docker/`. Keep the old import and class identity available to established callers.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
