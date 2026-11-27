<!-- Diana repository directory guide -->

# Procedural art templates

The JavaScript generator and viewer HTML provide a starting point for an
interactive art artifact. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`generator_template.js`](generator_template.js) | Source for generator template; invoked by the adjacent runtime or build recipe. |
| [`viewer.html`](viewer.html) | Runtime or build resource for viewer; consumed by the adjacent implementation. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Algorithmic art skill](../README.md).
