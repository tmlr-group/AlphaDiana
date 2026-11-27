<!-- Diana repository directory guide -->

# Bundled upstream skills

Each child has its own skill entry and supporting assets. Follow that entry
when using the skill. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`algorithmic-art/`](algorithmic-art/README.md) | The skill and its viewer templates generate and display seeded procedural art. |
| [`brand-guidelines/`](brand-guidelines/README.md) | The skill provides the upstream brand colors and typography used when styling visual artifacts. |
| [`canvas-design/`](canvas-design/README.md) | The skill defines a workflow for authoring static artwork. |
| [`claude-api/`](claude-api/README.md) | The skill links to HTTP and SDK examples and to shared API references. |
| [`doc-coauthoring/`](doc-coauthoring/README.md) | The skill guides writers from document context and draft through reader testing. |
| [`docx/`](docx/README.md) | The skill explains document editing, comments and tracked changes. |
| [`frontend-design/`](frontend-design/README.md) | The skill guides the design and implementation of web frontends. |
| [`internal-comms/`](internal-comms/README.md) | The skill routes common internal communications to examples for their intended audience. |
| [`mcp-builder/`](mcp-builder/README.md) | The skill organizes the reference and tooling used to design and evaluate an MCP server. |
| [`pdf/`](pdf/README.md) | The skill and references describe PDF document operations and forms. |
| [`pptx/`](pptx/README.md) | The skill and editing guides describe presentation creation and manipulation. |
| [`skill-creator/`](skill-creator/README.md) | The skill guides skill design, evaluation and iteration. |
| [`slack-gif-creator/`](slack-gif-creator/README.md) | The skill describes how to create compact animated GIFs for Slack. |
| [`theme-factory/`](theme-factory/README.md) | The skill and showcase describe palette and typography selections for generated artifacts. |
| [`web-artifacts-builder/`](web-artifacts-builder/README.md) | The skill describes how to create and package a web artifact from the bundled application starter. |
| [`webapp-testing/`](webapp-testing/README.md) | The skill describes browser-based tests against a local application. |
| [`xlsx/`](xlsx/README.md) | The skill guides workbook creation, editing and verification. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Skills](../README.md).
