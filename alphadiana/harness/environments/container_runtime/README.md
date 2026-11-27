# Shared container runtime

Container execution, SWE-bench image preparation and task CLI operations are
shared across environment adapters.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent_runtime.py`](agent_runtime.py) | Shared Podman-managed lifecycle for standard reasoning agent runtimes. |
| [`swebench_build.py`](swebench_build.py) | SWE-bench Docker/Podman image names, setup hardening, and build network hooks. |
| [`task_cli.py`](task_cli.py) | Small command shim for Podman-backed task-container helper scripts. |

## Container mechanism and caller policy

- This implementation supports the parent evaluation environment contracts; it does not select a benchmark agent.
- Keep session admission and trusted-verifier policy with the environment owner. Reuse Core process/container operations through the existing boundary.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/environments/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Evaluation environments](../README.md).
