# Robotics evaluation profiles

YAML inputs declare direct evaluation runs. Use these profiles for current experiments.

- [`liberopro_direct.yaml`](liberopro_direct.yaml) runs LIBERO-Pro.
- [`robocasa_direct.yaml`](robocasa_direct.yaml) runs RoboCasa.
- [`robodojo_fast10_direct.yaml`](robodojo_fast10_direct.yaml) runs the RoboDojo
  Fast10 direct VLA reference through the configured AlphaApollo recipe.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`liberopro_direct.yaml`](liberopro_direct.yaml) | Experiment recipe: liberopro direct; inspect its benchmark, agent, and runtime inputs. |
| [`robocasa_direct.yaml`](robocasa_direct.yaml) | Experiment recipe: robocasa direct; inspect its benchmark, agent, and runtime inputs. |
| [`robodojo_fast10_direct.yaml`](robodojo_fast10_direct.yaml) | Experiment recipe: robodojo fast10 direct; inspect its benchmark, agent, and runtime inputs. |

## Native episode inputs

- The profiles cover LIBERO-Pro, RoboCasa, and RoboDojo Fast10; they require the robotics companion and their documented simulator/policy runtime.
- RoboDojo reads `APOLLO_FAST10_DIRECT_RECIPE` and `APOLLO_PYTHON`. Apollo owns native episode execution.
- The Fast10 profile uses a prepared panel, native layout order, and native-episode scoring. Preserve the episode order during resume.

Parent guide: [Recorded experiment configurations](../README.md).
