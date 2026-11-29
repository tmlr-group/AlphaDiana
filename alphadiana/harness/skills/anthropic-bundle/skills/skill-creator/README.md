<!-- Diana repository directory guide -->

# Skill creation skill

The skill guides skill design, evaluation and iteration. Assets, scripts and
reusable evaluator roles support that workflow. This is part of the vendored
Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agents/`](agents/README.md) | Grader, comparator and analyzer instructions define the roles used to assess skill outputs. |
| [`assets/`](assets/README.md) | The evaluation review HTML template presents cases and results for human review. |
| [`eval-viewer/`](eval-viewer/README.md) | The generator assembles evaluation results into the HTML viewer for review. |
| [`references/`](references/README.md) | The schema reference defines the evaluation files and structured results that the scripts consume. |
| [`scripts/`](scripts/README.md) | These scripts validate, compare, report and package skill revisions. |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

Parent guide: [Bundled upstream skills](../README.md).
