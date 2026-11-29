# Example run profiles

Runnable examples show Pi, OpenCode and DeepSeek harness configuration,
training-capture settings and single-rollout inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`auditor/`](auditor/README.md) | kvstore.yaml runs two SkySynth KVStore cases. kvstore_suite.yaml runs the full six-case acceptance suite. |
| [`single_rollout/`](single_rollout/README.md) | These configurations use benchmark and scorer keys registered by AlphaDiana. |
| [`aime2026_opencode.yaml`](aime2026_opencode.yaml) | `aime` tasks with `opencode`; scorer `numeric`. |
| [`aime2026_prepared.yaml`](aime2026_prepared.yaml) | `aime_prepared` tasks with `direct_llm`; scorer `integer_answer`. |
| [`flashinfer_apollo.yaml`](flashinfer_apollo.yaml) | One selected `flashinfer_bench` definition with the `apollo` subject; scorer `flashinfer_bench`. |
| [`deepseek_harness.yaml`](deepseek_harness.yaml) | `custom` tasks with `deepseek_harness`; scorer `exact_match`. |
| [`opencode_campaign.yaml`](opencode_campaign.yaml) | Versioned campaign for `campaign-plan` / `campaign-run`; variants bind separate agent/runtime selections. |
| [`opencode_preparation.yaml`](opencode_preparation.yaml) | Agent-only preparation input for `alphadiana prepare-agent`; not an experiment. |
| [`pi.yaml`](pi.yaml) | `custom` tasks with `pi`; scorer `exact_match`. |
| [`pi_training_grpo.yaml`](pi_training_grpo.yaml) | Pi group-rollout training capture over custom tasks; requires its declared model/provider and capture inputs. |
| [`pi_training_sft.yaml`](pi_training_sft.yaml) | Pi supervised training capture over custom tasks; requires its declared model/provider and capture inputs. |

## Selecting an example

- `aime2026_opencode.yaml` requires its agent runtime and provider; `aime2026_prepared.yaml` requires a prepared dataset.
- `deepseek_harness.yaml` demonstrates the external harness adapter. Its external checkout and runtime prerequisites remain explicit.
- Use `auditor/` for controlled audit candidates and `single_rollout/` for controller-facing one-task executions.
- For a local demonstration without a model endpoint, use `examples/evaluate_local.py` at the repository root.

Parent guide: [Configuration map](../README.md).
