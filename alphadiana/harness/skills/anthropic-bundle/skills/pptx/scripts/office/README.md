<!-- Diana repository directory guide -->

# Office package utilities

The PowerPoint skill uses this directory. Pack, unpack and validate the
underlying Office XML package. The helpers support edits and the schemas
define the document rules. This is part of the vendored Anthropic skill
bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`helpers/`](helpers/README.md) | The PowerPoint skill uses this directory. |
| [`schemas/`](schemas/README.md) | The PowerPoint skill uses this directory. |
| [`validators/`](validators/README.md) | The PowerPoint skill uses this directory. |
| [`pack.py`](pack.py) | Pack a directory into a DOCX, PPTX, or XLSX file. |
| [`soffice.py`](soffice.py) | Helper for running LibreOffice (soffice) in environments where AF_UNIX sockets may be blocked (e.g., sandboxed VMs). |
| [`unpack.py`](unpack.py) | Unpack Office files (DOCX, PPTX, XLSX) for editing. |
| [`validate.py`](validate.py) | Validate DOCX or PPTX markup and relationships; shared validators do not implement XLSX validation. |

Parent guide: [PowerPoint utilities](../README.md).
