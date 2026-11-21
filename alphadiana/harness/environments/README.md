# Evaluation environments

Environment implementations own task sessions, containers and cleanup. The
registry chooses the environment and the container runtime handles shared low-
level operations.

- [`container_runtime`](container_runtime/)
- [`base.py`](base.py)
- [`local.py`](local.py)
