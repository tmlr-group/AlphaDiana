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

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
