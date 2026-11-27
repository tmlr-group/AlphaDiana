<!-- Diana repository directory guide -->

# Office XML schema families

The PowerPoint skill uses this directory. The child directories hold ISO
drawing and document schemas, ECMA packaging rules, compatibility rules and
Microsoft extensions. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`ecma/`](ecma/README.md) | The PowerPoint skill uses this directory. |
| [`ISO-IEC29500-4_2016/`](ISO-IEC29500-4_2016/README.md) | The PowerPoint skill uses this directory. |
| [`mce/`](mce/README.md) | The PowerPoint skill uses this directory. |
| [`microsoft/`](microsoft/README.md) | The PowerPoint skill uses this directory. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Office package utilities](../README.md).
