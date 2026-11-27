# OpenCode adapter

Prepare the OpenCode runtime and request settings, run a task and retain
outputs and usage. Deployment definitions provide the controller images.

Saved-run readers verify captured evidence offline. [Event evidence](event_evidence.py)
reads the JSONL stream and projects its native events. [Agent session evidence](agent_session_evidence.py)
binds exported SQLite session, message and part rows to the saved task and run.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deploy/`](deploy/README.md) | The Docker and Podman controller recipes define how to build the runtime that launches OpenCode tasks. |
| [`agent.py`](agent.py) | OpenCode agent wrapper with native multimodal support and SWE-bench container mode. |
| [`agent_session_evidence.py`](agent_session_evidence.py) | Task-bound native OpenCode SQLite exports; never infer agents from turn order. |
| [`configuration.py`](configuration.py) | Pure configuration contract for the registered OpenCode harness. |
| [`container_runtime.py`](container_runtime.py) | OpenCode runtime manager for task-local SWE-bench containers. |
| [`event_evidence.py`](event_evidence.py) | Task-bound OpenCode event files shared by usage and information-flow readers. |
| [`installation.py`](installation.py) | OpenCode package preparation shared by task and controller runtimes. |
| [`preparation.py`](preparation.py) | Explicit, leased preparation of immutable OpenCode controller images. |
| [`request_config.py`](request_config.py) | Bind OpenCode request controls to its native model-options consumer. |
| [`terminal.py`](terminal.py) | Terminal-bench-2 native agent backed by OpenCode inside the task container. |
| [`usage.py`](usage.py) | Observed OpenCode step usage, including explicit cache accounting. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
