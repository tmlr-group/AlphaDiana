<!-- Diana repository directory guide -->

# Claude API skill

The skill links to HTTP and SDK examples and to shared API references. Choose
the client language appropriate to the integration. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`csharp/`](csharp/README.md) | The upstream C# examples describe supported requests and client usage. |
| [`curl/`](curl/README.md) | The upstream curl examples describe supported requests and client usage. |
| [`go/`](go/README.md) | The upstream Go examples describe supported requests and client usage. |
| [`java/`](java/README.md) | The upstream Java examples describe supported requests and client usage. |
| [`php/`](php/README.md) | The upstream PHP examples describe supported requests and client usage. |
| [`python/`](python/README.md) | The upstream Python examples describe supported requests and client usage. |
| [`ruby/`](ruby/README.md) | The upstream Ruby examples describe supported requests and client usage. |
| [`shared/`](shared/README.md) | These notes explain agent design, supported services, error codes and common Managed Agents concepts. |
| [`typescript/`](typescript/README.md) | The upstream TypeScript examples describe supported requests and client usage. |
| [`LICENSE.txt`](LICENSE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

## Resource use and maintenance

- [SKILL.md](SKILL.md) is the skill entry point. Its declared references and scripts define the subject-facing workflow.
- Select the containing bundle through `agent.config.skill_folder`; staging behavior is documented in [the harness skill guide](../../../README.md).
- Retain upstream provenance and component licenses from [the bundle notices](../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Bundled upstream skills](../README.md).
