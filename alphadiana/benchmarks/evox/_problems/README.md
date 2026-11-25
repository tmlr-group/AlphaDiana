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
