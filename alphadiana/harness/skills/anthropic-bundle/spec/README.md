<!-- Diana repository directory guide -->

# Agent Skills specification

This document defines the upstream skill format implemented by this bundle.
This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent-skills-spec.md`](agent-skills-spec.md) | The spec is now located at <https://agentskills.io/specification> |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Skills](../README.md).
