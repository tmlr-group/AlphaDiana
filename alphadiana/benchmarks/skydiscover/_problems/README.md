# SkyDiscover task execution

[problems.py](../problems.py) owns the task loader and scorer registered under
the historical key `evox_problems`. These private modules run task-specific
evaluators and Podman sessions against the pinned SkyDiscover checkout.

- [podman.py](podman.py) handles container execution.
- [gpu_podman.py](gpu_podman.py) provides the GPU container runtime.
- [kernelbench.py](kernelbench.py) binds KernelBench tasks and GPU requirements.
  [kernelbench_podman.py](kernelbench_podman.py) runs that evaluator.
- [hotpot.py](hotpot.py) and [sky_festival.py](sky_festival.py) run the
  prompt-based evaluators.

The [SkyDiscover adapter guide](../README.md) explains both task-loading entry points
and their historical EvoX names.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`gpu_podman.py`](gpu_podman.py) | Own a local NVIDIA device while running a pinned SkyDiscover evaluator. |
| [`hotpot.py`](hotpot.py) | Run the pinned HotPotQA prompt evaluator in a private credential scope. |
| [`kernelbench.py`](kernelbench.py) | Resolve the official KernelBench seed and bind its explicit GPU allocation. |
| [`kernelbench_podman.py`](kernelbench_podman.py) | Run the official KernelBench evaluator on a specifically assigned local GPU. |
| [`podman.py`](podman.py) | Run the pinned SkyDiscover task evaluator through Podman. |
| [`sky_festival.py`](sky_festival.py) | Generate a Sky Festival image from a harness prompt and score the pinned rubric. |

## Verification

Use [tests for this capability](../../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [SkyDiscover task adapters](../README.md).
