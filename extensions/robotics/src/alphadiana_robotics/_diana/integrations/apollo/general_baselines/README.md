# General RoboDojo baseline method recipes

Diana-owned AlphaApollo method recipes for the RoboDojo general baselines
(see [General RoboDojo baselines](../../../../../../docs/benchmarks/robotics-general-baselines.md)).
Each recipe inherits an AlphaApollo RoboDojo default recipe and sets the
toolset and run identity:

| Recipe | Baseline | Inherits |
| --- | --- | --- |
| [`robodojo_general_vanilla_gpt.yaml`](robodojo_general_vanilla_gpt.yaml) | Vanilla model: seven robot tools only, `driver.options.workspace: null` | GPT default |
| [`robodojo_general_vanilla.yaml`](robodojo_general_vanilla.yaml) | Vanilla model | Qwen default |
| [`robodojo_general_pi_coding_gpt.yaml`](robodojo_general_pi_coding_gpt.yaml) | Pi coding agent: seven robot tools plus `read`, `bash`, `edit`, `write` and `robot_cli` | GPT default |
| [`robodojo_general_pi_coding.yaml`](robodojo_general_pi_coding.yaml) | Pi coding agent | Qwen default |

## Domain contract and usage

- Pi adds coding tools to the Vanilla model's robot operations; preserve that
  intervention in comparisons.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/integrations/README.md).

Parent guide: [Apollo robotics providers](../README.md).
