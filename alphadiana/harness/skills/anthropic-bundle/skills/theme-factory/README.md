<!-- Diana repository directory guide -->

# Artifact theme skill

The skill and showcase describe palette and typography selections for
generated artifacts. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`themes/`](themes/README.md) | Each theme reference provides the colors and fonts to apply to an artifact. |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |
| [`theme-showcase.pdf`](theme-showcase.pdf) | Tracked resource used by this directory: theme-showcase.pdf. |

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
