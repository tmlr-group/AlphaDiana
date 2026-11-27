<!-- Diana repository directory guide -->

# Skill evaluation viewer

The generator assembles evaluation results into the HTML viewer for review.
This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`generate_review.py`](generate_review.py) | Generate and serve a review page for eval results. |
| [`viewer.html`](viewer.html) | Runtime or build resource for viewer; consumed by the adjacent implementation. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Skill creation skill](../README.md).
