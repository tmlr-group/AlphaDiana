<!-- Diana repository directory guide -->

# Claude API with curl

The upstream curl examples describe supported requests and client usage. Start
with the local examples for the relevant endpoint. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`examples.md`](examples.md) | Use these examples when the user needs raw HTTP requests or is working in a language without an official SDK. |
| [`managed-agents.md`](managed-agents.md) | Use these examples when the user needs raw HTTP requests or is working without an SDK. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Claude API skill](../README.md).
