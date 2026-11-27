<!-- Diana repository directory guide -->

# Web artifact starter and bundler

The scripts initialize and bundle web artifacts. The archive supplies the UI
components used by the starter. This is part of the vendored Anthropic skill
bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bundle-artifact.sh`](bundle-artifact.sh) | Shell entry point for bundle artifact; inspect arguments and side effects before running. |
| [`init-artifact.sh`](init-artifact.sh) | Shell entry point for init artifact; inspect arguments and side effects before running. |
| [`shadcn-components.tar.gz`](shadcn-components.tar.gz) | Tracked resource used by this directory: shadcn-components.tar.gz. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Web artifact skill](../README.md).
