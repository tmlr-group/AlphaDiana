<!-- Diana repository directory guide -->

# PowerPoint skill

The skill and editing guides describe presentation creation and manipulation.
The scripts support slide and Office package operations. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`scripts/`](scripts/README.md) | The utilities create slides and thumbnails and clean presentation files. |
| [`editing.md`](editing.md) | When using an existing presentation as a template: |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`pptxgenjs.md`](pptxgenjs.md) | let pres = new pptxgen(); pres.layout = 'LAYOUT_16x9'; // or 'LAYOUT_16x10', 'LAYOUT_4x3', 'LAYOUT_WIDE' pres.author = 'Your Name'; pres.title = 'Presentation Title'; |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
