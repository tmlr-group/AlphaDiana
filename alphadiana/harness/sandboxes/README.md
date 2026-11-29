# Task sandboxes

This package owns task execution sessions and their sandbox lifecycles.
It contains local, Podman and ROCK adapters, reusable session pools, and
task-container setup. It does not manage Python dependency environments.

[`base.py`](base.py) defines the Sandbox and SandboxSession contracts.
[`registry.py`](registry.py) maps configured environment names to implementations.

- [`local.py`](local.py) manages local task sessions.
- [`podman.py`](podman.py) manages evaluation sessions in Podman containers
  using Core's Podman CLI wrapper.
- [`swebench_container.py`](swebench_container.py) and
  [`terminal_bench2.py`](terminal_bench2.py) set up task-specific containers.
- [`rock.py`](rock.py) manages remote sandboxes through ROCK.
- [`pool.py`](pool.py) gives the runner a fixed number of reusable sandbox
  sessions for concurrent evaluation. It replaces broken sessions and closes
  sessions during teardown.
- [`container_runtime/`](container_runtime/) holds helpers for agent runtime
  setup, SWE-bench image builds, and task commands. SWE-bench image build
  handling is shared by its sandbox and scorer.

[OpenClaw's gateway pool](../openclaw/gateway_pool.py) manages gateway
processes. The runner's sandbox pool manages task sessions.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`container_runtime/`](container_runtime/README.md) | Container execution, SWE-bench image preparation and task CLI operations are shared across environment adapters. |
| [`base.py`](base.py) | Base classes for sandbox execution environments. |
| [`local.py`](local.py) | Diana session contract over Core's shell-free local workspace mechanism. |
| [`podman.py`](podman.py) | Podman-backed sandbox implementation. |
| [`pool.py`](pool.py) | SandboxPool — manages a pool of pre-created sandbox sessions. |
| [`registry.py`](registry.py) | Sandbox registrations owned by this capability; no workflow imports. |
| [`rock.py`](rock.py) | ROCK sandbox adapter built on top of the official ROCK SDK. |
| [`rock_ports.py`](rock_ports.py) | Helpers for detecting and resolving local ROCK service ports. |
| [`swebench_container.py`](swebench_container.py) | Official SWE-bench instance-container sandbox backend. |
| [`terminal_bench2.py`](terminal_bench2.py) | TB2 task containers: workspace protocol, verifier execution, and retained snapshots. |

## Session lifetime

- Evaluation workflows select a session/sandbox through these contracts; Core provides reusable process and container mechanisms.
- Keep admission, cleanup, and trusted-verifier separation explicit. A reused session must respect its existing concurrency and state-lifetime contract.

## Verification

Use [tests for this capability](../../../tests/unit/harness/sandboxes/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
