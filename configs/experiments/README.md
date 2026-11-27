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
The [legacy path list](../legacy_experiment_paths.txt) records 73 published
paths under `configs/macro_runs/`, `configs/micro_runs/`, `configs/robotics/`,
and `configs/gears/`. New profiles live here only.

After editing a profile with a published legacy path, regenerate the legacy
files from the repository root and commit them with the source changes.

```bash
python3 scripts/validation/sync_experiment_configs.py --write
python3 scripts/validation/sync_experiment_configs.py --check
```

The repository layout test checks that each legacy file matches its source
byte for byte. Git checkouts and source archives contain these regular YAML
files. Existing commands and paper links can use them immediately.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`ale_bench/`](ale_bench/README.md) | The Pi feedback profile and its build inputs define the ALE public-feedback experiment variant. |
| [`bio/`](bio/README.md) | The seed-42 profiles record the inputs and settings used by the GEARS and mean baseline comparisons. |
| [`flashinfer_bench/`](flashinfer_bench/README.md) | Run these presets with the FlashInfer benchmark guide. |
| [`macro_runs/`](macro_runs/README.md) | This directory contains the release matrix for end-to-end benchmark runs. |
| [`micro_runs/`](micro_runs/README.md) | Runnable micro experiments for AlphaDiana. |
| [`robotics/`](robotics/README.md) | YAML inputs declare direct evaluation runs. |

## Recipe ownership and compatibility

- Create and edit reproduction recipes here. The owner subdirectory identifies the experiment scale or domain.
- After changing an existing historical recipe, run `python scripts/validation/sync_experiment_configs.py --write`.
- Then run `python scripts/validation/sync_experiment_configs.py --check` to compare all 73 published compatibility paths byte for byte.
- New profiles stay in this tree unless their historical path is deliberately added to the compatibility list.

Parent guide: [Configuration map](../README.md).
