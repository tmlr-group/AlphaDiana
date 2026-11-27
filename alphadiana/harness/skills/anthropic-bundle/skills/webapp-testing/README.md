<!-- Diana repository directory guide -->

# Web application testing skill

The skill describes browser-based tests against a local application. The
examples and server helper support reproducible runs. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`examples/`](examples/README.md) | Examples show console capture, element discovery and interaction with a local HTML page. |
| [`scripts/`](scripts/README.md) | The server helper owns setup and cleanup around a browser test command. |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
