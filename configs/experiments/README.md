# Recorded experiment configurations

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
| [`macro_runs/`](macro_runs/README.md) | End-to-end benchmark/harness experiments; the guide distinguishes the Qwen matrix and additional runtime profiles. |
| [`micro_runs/`](micro_runs/README.md) | Tool/Skill ablations and separately labeled Memory experiments with distinct state lifetimes. |
| [`robotics/`](robotics/README.md) | YAML inputs declare direct evaluation runs. |

Parent guide: [Configuration map](../README.md).
