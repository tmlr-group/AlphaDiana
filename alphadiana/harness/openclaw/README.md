# OpenClaw adapter

Configure the gateway and runtime, submit a task and capture the response,
terminal output and trace. Build and deployment definitions live under deploy.

The [archived task reader](archived_task_evidence.py) verifies a saved session
against its task and projects retained native messages without starting OpenClaw.

- [`deploy`](deploy/)
- [`agent.py`](agent.py)
- [`container_runtime.py`](container_runtime.py)
