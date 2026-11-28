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
| [`gateway.py`](gateway.py) | Shared authenticated readiness probes for runtime and dashboard services. |
| [`gateway_pool.py`](gateway_pool.py) | OpenClaw gateway pool: startup, leases, replenishment, quarantine, and shutdown. |
| [`integrity.py`](integrity.py) | Reject incomplete or tainted OpenClaw responses before benchmark scoring. |
| [`responses.py`](responses.py) | Pinned OpenClaw Responses transport for image-bearing native agent turns. |
| [`runtime.py`](runtime.py) | OpenClaw runtime manager for ROCK-backed execution. |
| [`security.py`](security.py) | Validate or generate the gateway token used by the OpenClaw adapter. |
| [`terminal.py`](terminal.py) | Terminal-bench-2 native agent backed by the OpenClaw CLI inside the task container. |
| [`trace.py`](trace.py) | Parse saved OpenClaw sessions and recover response, reasoning, and error evidence. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).

Gateway readiness uses authenticated `GET /v1/models`. Missing-route responses
(404/405) retain the runtime's existing readiness policy; authentication failures
and ROCK failure envelopes are rejected. Readiness does not invoke the model.
Runtime model warmup remains a separate optional step.

Deployment generates one resolved token for its sandbox pool. The evaluation
worker receives it through private in-memory deployment state. Public deployment
records omit it, and saved evaluation configuration masks credential fields.
