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
| [`validate.py`](validate.py) | Python source; see its owning module for the execution contract. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [PowerPoint utilities](../README.md).
