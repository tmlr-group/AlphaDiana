# ZeroClaw adapter

Configure the runtime, invoke the agent and capture terminal output and
traces. The deploy directory owns its bridge and image recipes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deploy/`](deploy/README.md) | The bridge and Dockerfiles define the interfaces and dependencies used to launch ZeroClaw in a controller container. |
| [`agent.py`](agent.py) | ZeroClaw agent wrapper for standard AlphaDiana benchmark runs. |
| [`runtime.py`](runtime.py) | ZeroClaw runtime manager for ROCK-proxied execution. |
| [`terminal.py`](terminal.py) | Terminal-bench-2 native agent backed by ZeroClaw inside the task container. |
| [`trace.py`](trace.py) | Project native ZeroClaw events without treating lifecycle logs as actions. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
