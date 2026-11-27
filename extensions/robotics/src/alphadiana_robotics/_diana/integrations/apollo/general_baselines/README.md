# General RoboDojo baseline method recipes

Diana-owned AlphaApollo method recipes for the RoboDojo general baselines
(see [General RoboDojo baselines](../../../../../../docs/benchmarks/robotics-general-baselines.md)):

- `robodojo_general_vanilla_gpt.yaml` and `robodojo_general_vanilla.yaml`: Vanilla model (seven robot tools only, `driver.options.workspace: null`) on the GPT and Qwen default recipes.
- `robodojo_general_pi_coding_gpt.yaml` and `robodojo_general_pi_coding.yaml`: Pi coding agent (seven robot tools plus `read`, `bash`, `edit`, `write` and `robot_cli`) on the GPT and Qwen default recipes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robodojo_general_pi_coding.yaml`](robodojo_general_pi_coding.yaml) | Apollo RoboDojo general-baseline overlay; inherits its declared defaults and sets the toolset and run identity. |
| [`robodojo_general_pi_coding_gpt.yaml`](robodojo_general_pi_coding_gpt.yaml) | Apollo RoboDojo general-baseline overlay; inherits its declared defaults and sets the toolset and run identity. |
| [`robodojo_general_vanilla.yaml`](robodojo_general_vanilla.yaml) | Apollo RoboDojo general-baseline overlay; inherits its declared defaults and sets the toolset and run identity. |
| [`robodojo_general_vanilla_gpt.yaml`](robodojo_general_vanilla_gpt.yaml) | Apollo RoboDojo general-baseline overlay; inherits its declared defaults and sets the toolset and run identity. |

## Domain contract and usage

- Four recipes select Vanilla or Pi with GPT/Qwen variants.
- Vanilla exposes seven robot tools. Pi adds coding tools to those robot operations; preserve that intervention in comparisons.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/integrations/README.md).

Parent guide: [Apollo robotics providers](../README.md).
