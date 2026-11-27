# General RoboDojo baseline method recipes

Diana-owned AlphaApollo method recipes for the RoboDojo general baselines
(see [General RoboDojo baselines](../../../../../../docs/benchmarks/robotics-general-baselines.md)):

- `robodojo_general_vanilla_gpt.yaml` and `robodojo_general_vanilla.yaml`: Vanilla model (seven robot tools only, `driver.options.workspace: null`) on the GPT and Qwen default recipes.
- `robodojo_general_pi_coding_gpt.yaml` and `robodojo_general_pi_coding.yaml`: Pi coding agent (seven robot tools plus `read`, `bash`, `edit`, `write` and `robot_cli`) on the GPT and Qwen default recipes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robodojo_general_pi_coding.yaml`](robodojo_general_pi_coding.yaml) | YAML configuration for robodojo general pi coding. |
| [`robodojo_general_pi_coding_gpt.yaml`](robodojo_general_pi_coding_gpt.yaml) | YAML configuration for robodojo general pi coding gpt. |
| [`robodojo_general_vanilla.yaml`](robodojo_general_vanilla.yaml) | YAML configuration for robodojo general vanilla. |
| [`robodojo_general_vanilla_gpt.yaml`](robodojo_general_vanilla_gpt.yaml) | YAML configuration for robodojo general vanilla gpt. |

## Domain contract and usage

- Four recipes select Vanilla or Pi with GPT/Qwen variants.
- Vanilla exposes seven robot tools. Pi adds coding tools to those robot operations; preserve that intervention in comparisons.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Apollo robotics providers](../README.md).
