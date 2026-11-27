# GEARS baseline profiles

These generated YAML files retain the original paths for existing commands.
Use the [maintained GEARS profiles](../experiments/bio/README.md) for new
commands and config edits.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`norman_seed42_cell_mean.yaml`](norman_seed42_cell_mean.yaml) | Experiment recipe: norman seed42 cell mean; inspect its benchmark, agent, and runtime inputs. |
| [`norman_seed42_gears.yaml`](norman_seed42_gears.yaml) | Experiment recipe: norman seed42 gears; inspect its benchmark, agent, and runtime inputs. |
| [`norman_seed42_train_mean.yaml`](norman_seed42_train_mean.yaml) | Experiment recipe: norman seed42 train mean; inspect its benchmark, agent, and runtime inputs. |

## Compatibility path ownership

- This folder preserves published paths. The matching [canonical experiment owner](../experiments/bio/README.md) owns new recipes and detailed reproduction instructions.
- Edit canonical YAML, then run `python scripts/validation/sync_experiment_configs.py --write` from the repository root.
- Run the same command with `--check` to verify byte identity. Keep Tool/Skill paper comparisons and the Memory extension labeled separately.

Parent guide: [Configuration map](../README.md).
