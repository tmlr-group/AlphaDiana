# CI integration example

The example workflow shows how a consumer can check the installed native
workspace boundary.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native-workspace-gate.yml`](native-workspace-gate.yml) | YAML configuration for native-workspace-gate. |

## Consumer integration requirements

- `native-workspace-gate.yml` reads existing saved evidence through a configured workspace URL, ID, credential secret, and gate input.
- Copy and configure the template in the consuming repository. It does not run merely because it exists under examples.
- The template pins CLI 0.2.1; the approved combination currently pins CLI 0.2.2. Qualify the chosen consumer version explicitly.

Parent guide: [Executable public API examples](../README.md).
