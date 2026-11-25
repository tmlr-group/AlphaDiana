# Recorded experiment configurations

`macro_runs/` retains end-to-end benchmark/harness experiments. `micro_runs/`
retains paper Tool/Skill ablations and the separately labeled Memory extension.
[`robotics/`](robotics/README.md) contains robotics experiments.
[`bio/`](bio/README.md) contains Bio experiments, including the GEARS baselines.

The historical `configs/macro_runs`, `configs/micro_runs`, `configs/robotics`
and `configs/gears` paths retain regular YAML files for existing commands and
paper links. Contract tests check experiment settings for macro runs, micro runs
and robotics, and byte equality for the three historical GEARS profiles. Update
both copies when changing a historical profile. The source archive requires
regular files. New examples and commands should use `configs/experiments/...`.
Acceptance configurations live in `configs/acceptance/`, and single-rollout
documentation in `configs/examples/`.
