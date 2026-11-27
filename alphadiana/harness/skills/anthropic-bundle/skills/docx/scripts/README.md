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

Parent guide: [Word document skill](../README.md).
