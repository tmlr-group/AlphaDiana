# Recorded experiment configurations

`macro_runs/` retains end-to-end benchmark/harness experiments. `micro_runs/`
retains paper Tool/Skill ablations and the separately labeled Memory extension.
`robotics/` retains the existing robotics configurations. This move changes
ownership and navigation, not the declared model, sample, budget or task settings.

The historical `configs/macro_runs`, `configs/micro_runs` and `configs/robotics`
paths retain regular-file compatibility snapshots so existing commands and
paper links resolve to exactly the same YAML bytes. Contract tests enforce the
complete YAML file set and byte equality; maintain both copies when intentionally
changing a historical experiment. These regular files are required by the
approved source-archive validator, which rejects symlinks. New examples and
commands should use `configs/experiments/...`. Acceptance configurations remain
in `configs/acceptance/`, and single-rollout documentation in `configs/examples/`.
