<!-- Diana repository directory guide -->

# Word comment XML templates

The XML parts supply comment, ID and people records for the document-editing
utilities. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`comments.xml`](comments.xml) | Runtime or build resource for comments; consumed by the adjacent implementation. |
| [`commentsExtended.xml`](commentsExtended.xml) | Runtime or build resource for commentsExtended; consumed by the adjacent implementation. |
| [`commentsExtensible.xml`](commentsExtensible.xml) | Runtime or build resource for commentsExtensible; consumed by the adjacent implementation. |
| [`commentsIds.xml`](commentsIds.xml) | Runtime or build resource for commentsIds; consumed by the adjacent implementation. |
| [`people.xml`](people.xml) | Runtime or build resource for people; consumed by the adjacent implementation. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Word document utilities](../README.md).
