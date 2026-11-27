# Example run profiles

Runnable examples show Pi, OpenCode and DeepSeek harness configuration,
training-capture settings and single-rollout inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`auditor/`](auditor/README.md) | kvstore.yaml runs two SkySynth KVStore cases. kvstore_suite.yaml runs the full six-case acceptance suite. |
| [`single_rollout/`](single_rollout/README.md) | These configurations use benchmark and scorer keys registered by AlphaDiana. |
| [`aime2026_opencode.yaml`](aime2026_opencode.yaml) | Experiment recipe: aime2026 opencode; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_prepared.yaml`](aime2026_prepared.yaml) | Experiment recipe: aime2026 prepared; inspect its benchmark, agent, and runtime inputs. |
| [`deepseek_harness.yaml`](deepseek_harness.yaml) | Experiment recipe: deepseek harness; inspect its benchmark, agent, and runtime inputs. |
| [`opencode_campaign.yaml`](opencode_campaign.yaml) | Experiment recipe: opencode campaign; inspect its benchmark, agent, and runtime inputs. |
| [`opencode_preparation.yaml`](opencode_preparation.yaml) | Experiment recipe: opencode preparation; inspect its benchmark, agent, and runtime inputs. |
| [`pi.yaml`](pi.yaml) | Experiment recipe: pi; inspect its benchmark, agent, and runtime inputs. |
| [`pi_training_grpo.yaml`](pi_training_grpo.yaml) | Experiment recipe: pi training grpo; inspect its benchmark, agent, and runtime inputs. |
| [`pi_training_sft.yaml`](pi_training_sft.yaml) | Experiment recipe: pi training sft; inspect its benchmark, agent, and runtime inputs. |

## Selecting an example

- `aime2026_opencode.yaml` requires its agent runtime and provider; `aime2026_prepared.yaml` requires a prepared dataset.
- `deepseek_harness.yaml` demonstrates the external harness adapter. Its external checkout and runtime prerequisites remain explicit.
- Use `auditor/` for controlled audit candidates and `single_rollout/` for controller-facing one-task executions.
- For a local demonstration without a model endpoint, use `examples/evaluate_local.py` at the repository root.

Parent guide: [Configuration map](../README.md).
