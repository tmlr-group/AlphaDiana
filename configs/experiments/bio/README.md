# Bio experiment configurations

## GEARS baseline profiles

The seed-42 profiles record the inputs and settings used by the GEARS and mean
baseline comparisons.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`norman_seed42_cell_mean.yaml`](norman_seed42_cell_mean.yaml) | Experiment recipe: norman seed42 cell mean; inspect its benchmark, agent, and runtime inputs. |
| [`norman_seed42_gears.yaml`](norman_seed42_gears.yaml) | Experiment recipe: norman seed42 gears; inspect its benchmark, agent, and runtime inputs. |
| [`norman_seed42_train_mean.yaml`](norman_seed42_train_mean.yaml) | Experiment recipe: norman seed42 train mean; inspect its benchmark, agent, and runtime inputs. |

## Prepared Bio comparisons

- The seed-42 profiles compare GEARS, cell-mean, and train-mean methods over the prepared Bio protocol.
- `${VC_WORKSPACE}` locates manifests and model registries; `${VC_REPO}` locates result outputs.
- Install the Bio companion and prepare the declared data/model inputs. Public manifests feed tasks; private manifests belong only to scoring.

Parent guide: [Recorded experiment configurations](../README.md).
