<!-- Diana repository directory guide -->

# Office XML edit helpers

The PowerPoint skill uses this directory. These tools merge adjacent runs and
simplify redlines during package editing. This is part of the vendored
Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`merge_runs.py`](merge_runs.py) | Merge adjacent runs with identical formatting in DOCX. |
| [`simplify_redlines.py`](simplify_redlines.py) | Simplify tracked changes by merging adjacent w:ins or w:del elements. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Office package utilities](../README.md).
