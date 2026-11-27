<!-- Diana repository directory guide -->

# Office package utilities

Pack and unpack DOCX, PPTX, or XLSX packages. Schema validation supports
DOCX and PPTX only. For workbook recalculation, use the parent `recalc.py`.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`helpers/`](helpers/README.md) | DOCX text-run and tracked-change helpers retained in the shared Office layout. |
| [`schemas/`](schemas/README.md) | OOXML schemas used by the DOCX and PPTX validators. |
| [`validators/`](validators/README.md) | DOCX, PPTX, and Word tracked-change validators; no XLSX validator is implemented. |
| [`pack.py`](pack.py) | Pack a directory into a DOCX, PPTX, or XLSX file. |
| [`soffice.py`](soffice.py) | Helper for running LibreOffice (soffice) in environments where AF_UNIX sockets may be blocked (e.g., sandboxed VMs). |
| [`unpack.py`](unpack.py) | Unpack Office files (DOCX, PPTX, XLSX) for editing. |
| [`validate.py`](validate.py) | Validate DOCX or PPTX packages, optionally comparing an original file and repairing supported markup issues. |

Parent guide: [Spreadsheet utilities](../README.md).
