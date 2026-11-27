<!-- Diana repository directory guide -->

# Skill evaluation roles

Grader, comparator and analyzer instructions define the roles used to assess
skill outputs. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analyzer.md`](analyzer.md) | Analyze blind comparison results to understand WHY the winner won and generate improvement suggestions. |
| [`comparator.md`](comparator.md) | Compare two outputs WITHOUT knowing which skill produced them. |
| [`grader.md`](grader.md) | Evaluate expectations against an execution transcript and outputs. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Skill creation skill](../README.md).
