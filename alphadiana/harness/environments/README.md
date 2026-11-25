# Evaluation environments

[`base.py`](base.py) defines the sandbox and task session contracts.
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
