# Shared native harness internals

The native path admits configuration, invokes processes or containers and
retains evidence. Platform-specific process controls live beside the
deployment bridge.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deploy/`](deploy/README.md) | The build definition and dependency locks package the Python bridge and Node Pi runtime. |
| [`configuration.py`](configuration.py) | Validate native harness configuration and candidate content before execution. |
| [`container_runtime.py`](container_runtime.py) | Build and run native agent payloads inside disposable task containers. |
| [`delivery.py`](delivery.py) | Recover truncated attach delivery from this invocation's private conmon spool. |
| [`evidence.py`](evidence.py) | Preserve partial native protocol evidence without inventing a scored answer. |
| [`invocation.py`](invocation.py) | Native CLI execution in Podman or explicit host processes for trusted tasks. |
| [`isolation.py`](isolation.py) | Host side of an isolated Pi task container: model proxy and unix-socket routes. |
| [`macos_process.py`](macos_process.py) | Kernel-labelled ownership for trusted macOS native invocations. |
| [`macos_sandbox.py`](macos_sandbox.py) | Explicit read allowlist for native generation, applied before plugin startup. |
| [`process.py`](process.py) | Owned subprocess execution for native CLI and JSON bridge harnesses. |

## Shared native implementation

- The supported import surface is `alphadiana.harness.native`. This directory owns its shared invocation, transport, process, and capture implementation.
- Adapter-specific command construction belongs with the adapter. The deployable bridge and pinned dependencies stay under `deploy/`.
- Check cancellation, worker ownership, and evidence transport when changing native execution behavior.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
