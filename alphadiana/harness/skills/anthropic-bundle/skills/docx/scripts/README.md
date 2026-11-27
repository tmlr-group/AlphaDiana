<!-- Diana repository directory guide -->

# Word document utilities

The change and comment commands update Word files. The Office helpers and XML
templates support those edits. This is part of the vendored Anthropic skill
bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`office/`](office/README.md) | The Word skill uses this directory. |
| [`templates/`](templates/README.md) | The XML parts supply comment, ID and people records for the document-editing utilities. |
| [`accept_changes.py`](accept_changes.py) | Accept all tracked changes in a DOCX file using LibreOffice. |
| [`comment.py`](comment.py) | Add comments to DOCX documents. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Word document skill](../README.md).
