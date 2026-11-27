<!-- Diana repository directory guide -->

# PDF skill

The skill and references describe PDF document operations and forms. The
scripts produce or inspect PDF artifacts. This is part of the vendored
Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`scripts/`](scripts/README.md) | The scripts inspect form fields and geometry, create validation overlays and render pages to images. |
| [`forms.md`](forms.md) | **CRITICAL: You MUST complete these steps in order. |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`reference.md`](reference.md) | This document contains advanced PDF processing features, detailed examples, and additional libraries not covered in the main skill instructions. |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
