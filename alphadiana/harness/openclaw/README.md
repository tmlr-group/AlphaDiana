# OpenClaw adapter

Configure the gateway and runtime, submit a task and capture the response,
terminal output and trace. Build and deployment definitions live under deploy.

The [archived task reader](archived_task_evidence.py) verifies a saved session
against its task and projects retained native messages without starting OpenClaw.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deploy/`](deploy/README.md) | Image recipes and runtime configurations define the controller and supported gateway variants. |
| [`agent.py`](agent.py) | OpenClaw agent wrapper. |
| [`archived_task_evidence.py`](archived_task_evidence.py) | Read the retained OpenClaw task session without guessing tool causality. |
| [`container_runtime.py`](container_runtime.py) | OpenClaw runtime manager for task-local SWE-bench containers. |
| [`gateway_pool.py`](gateway_pool.py) | OpenClaw gateway pool: startup, leases, replenishment, quarantine, and shutdown. |
| [`integrity.py`](integrity.py) | Reject incomplete or tainted OpenClaw responses before benchmark scoring. |
| [`responses.py`](responses.py) | Pinned OpenClaw Responses transport for image-bearing native agent turns. |
| [`runtime.py`](runtime.py) | OpenClaw runtime manager for ROCK-backed execution. |
| [`security.py`](security.py) | Validate or generate the gateway token used by the OpenClaw adapter. |
| [`terminal.py`](terminal.py) | Terminal-bench-2 native agent backed by the OpenClaw CLI inside the task container. |
| [`trace.py`](trace.py) | Parse saved OpenClaw sessions and recover response, reasoning, and error evidence. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
