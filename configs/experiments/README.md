# Recorded experiment configurations

`macro_runs/` retains end-to-end benchmark/harness experiments. `micro_runs/`
retains paper Tool/Skill ablations and the separately labeled Memory extension.
[`robotics/`](robotics/README.md) contains robotics experiments.
[`bio/`](bio/README.md) contains Bio experiments, including the GEARS baselines.
[`ale_bench/`](ale_bench/README.md) and [`flashinfer_bench/`](flashinfer_bench/README.md)
contain their benchmark run presets.

Acceptance configurations live in `configs/acceptance/`, and single-rollout
documentation in `configs/examples/`.

## Maintaining experiment YAML

Edit experiment YAML here and use these paths in new commands and examples.
The [legacy path list](../legacy_experiment_paths.txt) records 79 published
paths under `configs/macro_runs/`, `configs/micro_runs/`, `configs/robotics/`,
`configs/gears/`, and `configs/flashinfer_bench/`. New profiles live here only.

After editing a profile with a published legacy path, regenerate the legacy
files from the repository root and commit them with the source changes.

```bash
python3 scripts/validation/sync_experiment_configs.py --write
python3 scripts/validation/sync_experiment_configs.py --check
```

The repository layout test checks that each legacy file matches its source
byte for byte. Git checkouts and source archives contain these regular YAML
files. Existing commands and paper links can use them immediately.
