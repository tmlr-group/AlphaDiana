# EvoX Problems execution

[problems.py](../problems.py) owns the registered benchmark and
scorer. These private modules run its task-specific evaluators and Podman
sessions against the pinned SkyDiscover checkout.

- [podman.py](podman.py) handles container execution.
- [gpu_podman.py](gpu_podman.py) provides the GPU container runtime.
- [kernelbench.py](kernelbench.py) binds KernelBench tasks and GPU requirements.
  [kernelbench_podman.py](kernelbench_podman.py) runs that evaluator.
- [hotpot.py](hotpot.py) and [sky_festival.py](sky_festival.py) run the
  prompt-based evaluators.

The [EvoX benchmark guide](../README.md) lists the two EvoX entry points.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`gpu_podman.py`](gpu_podman.py) | Own a local NVIDIA device while running a pinned SkyDiscover evaluator. |
| [`hotpot.py`](hotpot.py) | Run the pinned HotPotQA prompt evaluator in a private credential scope. |
| [`kernelbench.py`](kernelbench.py) | Resolve the official KernelBench seed and bind its explicit GPU allocation. |
| [`kernelbench_podman.py`](kernelbench_podman.py) | Run the official KernelBench evaluator on a specifically assigned local GPU. |
| [`podman.py`](podman.py) | Run the pinned EvoX container evaluator through Podman. |
| [`sky_festival.py`](sky_festival.py) | Generate a Sky Festival image from a harness prompt and score the pinned rubric. |

## Using and changing this adapter

- These problem implementations belong to the EvoX benchmark contract. Keep problem identity, score orientation, and evaluator inputs aligned.
- Use [the EvoX guide](../README.md) for preparation and execution profiles.

## Verification

Use [tests for this capability](../../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [EvoX benchmarks](../README.md).
