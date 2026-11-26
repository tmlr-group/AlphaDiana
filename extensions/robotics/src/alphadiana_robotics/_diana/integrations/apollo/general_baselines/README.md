# General RoboDojo baseline method recipes

Diana-owned AlphaApollo method recipes for the RoboDojo general baselines
(see [General RoboDojo baselines](../../../../../../docs/benchmarks/robotics-general-baselines.md)):

- `robodojo_general_vanilla_gpt.yaml` and `robodojo_general_vanilla.yaml`: Vanilla model (seven robot tools only, `driver.options.workspace: null`) on the GPT and Qwen default recipes.
- `robodojo_general_pi_coding_gpt.yaml` and `robodojo_general_pi_coding.yaml`: Pi coding agent (seven robot tools plus `read`, `bash`, `edit`, `write` and `robot_cli`) on the GPT and Qwen default recipes.
